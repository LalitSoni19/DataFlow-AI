"""Natural-language analytics assistant and query planner."""

from __future__ import annotations

import calendar
import json
import logging
import re
from dataclasses import asdict, dataclass
from datetime import date
from typing import Any

from dataflow_ai.ai.llm_client import LLMClient, LLMError, OllamaClient
from dataflow_ai.ai.prompts import (
    INSIGHT_SYSTEM_PROMPT,
    build_insight_system_prompt,
    build_sql_repair_prompt,
    build_sql_router_system_prompt,
)
from dataflow_ai.ai.retrieval import MetadataRetriever, RetrievedDocument
from dataflow_ai.ai.sql_guard import SafeSQLExecutor, SQLSafetyError
from dataflow_ai.settings import Settings
from dataflow_ai.utils import mask_record_pii, redact_pii_text, sanitize_secret_string
from dataflow_ai.warehouse.repository import WarehouseRepository

logger = logging.getLogger(__name__)

_OFF_TOPIC_MARKER = "OFF_TOPIC"
_OFF_TOPIC_ANSWER = (
    "I can only answer questions about your e-commerce analytics data — "
    "such as sales, revenue, customers, products, orders, regions, and trends. "
    "Please ask a question related to your warehouse data."
)


_CURRENCY_SCOPE = re.compile(
    r"\b(?:(?:(?:for|in|across)\s+)?(?:all|each|every|different)\s+currenc(?:y|ies)"
    r"|(?:by|per)\s+currency|across\s+currencies|currency[ -]wise)\b", re.I
)


class _OffTopicError(Exception):
    """Raised when the LLM determines a question is outside the project data scope."""


@dataclass(frozen=True)
class AssistantResponse:
    answer: str
    sql: str | None
    parameters: list[Any]
    rows: list[dict[str, Any]]
    source_documents: list[str]
    provider: str
    request_id: str
    warning: str | None = None
    mode: str = "warehouse_query"
    data_grounded: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class QueryPlan:
    kind: str
    sql: str
    parameters: list[Any]


@dataclass(frozen=True)
class ModelDecision:
    """Parsed decision returned by the router LLM."""

    intent: str
    sql: str | None = None
    answer: str | None = None
    count: int | None = None


class AnalyticsAssistant:
    """Translates natural language questions into safe SQL and executes them."""

    def __init__(self, settings: Settings, repository: WarehouseRepository | None = None) -> None:
        self.settings = settings
        self.repository = repository or WarehouseRepository(settings)
        self.retriever = MetadataRetriever.from_project_docs(settings.project_root / "docs")
        self.executor = SafeSQLExecutor(self.repository, reporting_only=True)
        self.llm = self._configured_llm()

    def ask(self, question: str) -> AssistantResponse:
        normalized = question.strip()
        if not normalized:
            raise ValueError("A question is required.")

        sources = self.retriever.search(normalized)
        logged_question = redact_pii_text(normalized)
        warning: str | None = None

        if _CURRENCY_SCOPE.search(normalized) and self.repository.active_sales_mode() == "flexible":
            return self._currency_breakdown(normalized, logged_question, sources)

        if self.llm is not None:
            provider = type(self.llm).__name__
            try:
                decision = self._decision_from_llm(normalized, sources)
                if decision.intent == "regional_customer_ranking" and decision.count is not None:
                    return self._rank_customers_by_region(decision.count, normalized, sources, logged_question, provider)
                if decision.intent == "warehouse_query" and decision.sql:
                    return self._execute_and_respond(
                        QueryPlan("llm", decision.sql, []), normalized, sources, provider, logged_question
                    )
                if decision.intent == "sales_guidance":
                    return self._respond_without_query(
                        answer=decision.answer or "I can help with a sales strategy question. Could you share your goal, audience, and sales channel?",
                        status="guidance_completed",
                        provider=provider,
                        logged_question=logged_question,
                        sources=sources,
                        mode="sales_guidance",
                        data_grounded=False,
                    )
                if decision.intent == "clarify":
                    return self._respond_without_query(
                        answer=decision.answer or "What sales metric, timeframe, or segment should I focus on?",
                        status="clarification_requested",
                        provider=provider,
                        logged_question=logged_question,
                        sources=sources,
                        mode="clarify",
                        data_grounded=False,
                    )
                return self._respond_without_query(
                    answer=_OFF_TOPIC_ANSWER,
                    status="off_topic",
                    provider=provider,
                    logged_question=logged_question,
                    sources=sources,
                    mode="out_of_scope",
                    data_grounded=False,
                )
            except LLMError as error:
                clean_err = sanitize_secret_string(str(error))
                warning = f"LLM unavailable, falling back to built-in rules ({clean_err})."
                logger.warning("LLM routing failed, falling back to local rules: %s", clean_err)
            except Exception as error:  # noqa: BLE001
                clean_err = sanitize_secret_string(str(error))
                warning = f"LLM query failed, falling back to built-in rules ({clean_err})."
                logger.warning("LLM routing failed, falling back to local rules: %s", clean_err)

        metric = normalized.lower().strip(" ?.")
        ranking = re.fullmatch(
            r"(?:(?:show(?: me)?|list|give me|who are)\s+)?(?:the\s+)?top\s+(?P<count>[1-9]\d{0,2})\s+"
            r"(?:(?:(?:maximum|highest)\s+)?(?:net\s+)?revenue\s+(?:generated\s+)?by\s+)?"
            r"customers?\s+(?:by|per|in each)\s+region"
            r"(?:\s+(?:by\s+(?:net\s+)?revenue))?"
            r"(?:[,\s]+(?:and\s+)?sort(?:ed)?(?:\s+them)?(?:\s+by\s+(?:net\s+)?revenue)?"
            r"(?:\s+(?:in\s+)?(?:descending|decreasing|decresing)(?:\s+order)?)?)?",
            " ".join(metric.split()),
        )
        if ranking:
            count = int(ranking["count"])
            return self._rank_customers_by_region(count, normalized, sources, logged_question, "local_rules", warning)
        if metric in {"gross sales", "what are gross sales", "total discounts", "average order value", "what is average order value"}:
            flexible = self.repository.active_sales_mode() == "flexible"
            table = "analytics.flex_sales_reporting" if flexible else "analytics.fact_sales"
            net = "revenue" if flexible else "net_revenue"
            if "gross" in metric:
                expression = "CASE WHEN COUNT(quantity * unit_price) = COUNT(*) THEN SUM(quantity * unit_price) END"
                label = "gross_sales"
            elif "discount" in metric:
                field = "discount" if flexible else "discount_amount"
                expression = f"CASE WHEN COUNT({field}) = COUNT(*) THEN SUM({field}) END"
                label = "discounts"
            else:
                expression = f"CASE WHEN COUNT(order_id) = COUNT(*) AND COUNT({net}) = COUNT(*) THEN SUM({net}) / NULLIF(COUNT(DISTINCT order_id),0) END"
                label = "average_order_value"
            plan = QueryPlan("business_metric", f"SELECT {expression} AS {label} FROM {table}", [])
            return self._execute_and_respond(plan, normalized, sources, "local_rules", logged_question, warning)
        provider = "local_rules"
        plan = self._plan_local_query(normalized)

        if plan is None:
            if not warning and not self._is_sales_domain_question(normalized):
                return self._respond_without_query(
                    answer=_OFF_TOPIC_ANSWER,
                    status="off_topic",
                    provider=provider,
                    logged_question=logged_question,
                    sources=sources,
                    mode="out_of_scope",
                    data_grounded=False,
                    warning=warning,
                )
            return self._respond_without_query(
                answer=(
                    "I need the configured sales AI provider to answer that open-ended sales question. "
                    "Offline I can show a KPI overview, top products, top customers by region, "
                    "regional revenue, and dated month-over-month changes."
                ),
                status="not_supported",
                provider=provider,
                logged_question=logged_question,
                sources=sources,
                mode="clarify",
                data_grounded=False,
                warning=warning,
            )

        return self._execute_and_respond(plan, normalized, sources, provider, logged_question, warning)

    def _currency_breakdown(self, question: str, logged_question: str, sources: list[RetrievedDocument]) -> AssistantResponse:
        """Sum the mapped net measure across currencies without changing dashboard scope."""
        text = _CURRENCY_SCOPE.sub(" ", question.lower().replace("_", " ")).strip(" ?.!")
        parts = re.split(r"\b(?:excluding|exclude|except(?: for)?|without|omitting)\b", text, maxsplit=1)
        metric_words = set(re.findall(r"[\w]+", parts[0]))
        allowed = set("please show give me what is are the calculate find sum totals total of net amount amounts sales revenue tell how much was received aggregated combined separately broken down grouped by from split for all each every across different in by per currencies currency wise and after break down breakdown grouped group orders".split())
        excluded = []
        if len(parts) == 2:
            labels = re.sub(r"\b(?:orders?|statuses|status|transactions?|that|were|are|marked|as)\b", "", parts[1])
            excluded = [s.strip() for s in re.split(r"[,/]|\b(?:or|and)\b", labels) if s.strip()]
        valid_statuses = all(re.fullmatch(r"[a-z]+(?:[ -][a-z]+)?", s) for s in excluded)
        if (not metric_words.intersection({"sales", "revenue", "amount", "amounts", "net"})
                or metric_words - allowed or not valid_statuses or (len(parts) == 2 and not excluded)):
            return self._respond_without_query(
                answer="I can total net sales by currency for this upload. Specify any order statuses to exclude, for example “net sales by currency excluding returned orders”.",
                status="clarification_requested", provider="local_rules", logged_question=logged_question,
                sources=sources, mode="clarify", data_grounded=False,
            )
        statuses = list(dict.fromkeys(excluded))
        if {"cancelled", "canceled"}.intersection(statuses):
            statuses = list(dict.fromkeys([*statuses, "cancelled", "canceled"]))
        parameters = statuses or ["completed", "paid", "fulfilled", "delivered"]
        operator = "NOT IN" if excluded else "IN"
        placeholders = ", ".join("?" for _ in parameters)
        sql = f"""WITH scoped AS (
            SELECT currency_code, net_revenue,
                   lower(trim(coalesce(status, 'unknown'))) {operator} ({placeholders}) AS included
            FROM analytics.flex_sales_classified
        )
        SELECT currency_code,
               CASE WHEN count(*) FILTER (WHERE included) = 0 THEN 0
                    ELSE round(sum(net_revenue) FILTER (WHERE included), 2) END AS net_total
        FROM scoped GROUP BY currency_code ORDER BY currency_code"""
        rows = self.repository.fetch_all(sql, parameters)
        basis = ("Excluded order statuses: " + ", ".join(excluded) if excluded else
                 "Included order statuses: completed, paid, fulfilled, delivered")
        amounts = [f"{r['currency_code']} {r['net_total']:,.2f}" if r["net_total"] is not None
                   else f"{r['currency_code']} (no reported amount)" for r in rows]
        answer = (basis + ".\n" + "\n".join(amounts)) if rows else "No currency totals are available for this upload."
        request_id = self.repository.audit_ai_query(question=logged_question, generated_sql=sql,
                            execution_status="completed", provider="local_rules", row_count=len(rows))
        return AssistantResponse(answer, sql, parameters, rows, [s.source for s in sources], "local_rules", request_id)

    def _rank_customers_by_region(
        self, count: int, question: str, sources: list[RetrievedDocument], logged_question: str,
        provider: str, warning: str | None = None,
    ) -> AssistantResponse:
        if self.repository.active_sales_mode() == "flexible":
            mapping = (self.repository.flexible_sales_profile() or {}).get("semantic_mapping", {})
            if missing := [field for field in ("customer", "region") if field not in mapping]:
                return self._respond_without_query(
                    answer=f"To rank customers within each region, the sales upload needs a {' and '.join(missing)} field.",
                    status="clarification_requested", provider=provider, logged_question=logged_question,
                    sources=sources, mode="clarify", data_grounded=False, warning=warning,
                )
            totals = """SELECT region, customer_name, SUM(revenue) AS revenue
                        FROM analytics.flex_sales_reporting
                        WHERE revenue IS NOT NULL
                        GROUP BY region, customer_id, customer_name
                        HAVING COUNT(DISTINCT NULLIF(customer_id, 'Unknown')) > 0"""
        else:
            totals = """SELECT f.region, c.customer_name, SUM(f.net_revenue) AS revenue
                        FROM analytics.fact_sales AS f
                        JOIN analytics.dim_customer AS c ON c.customer_id = f.customer_id
                        GROUP BY f.region, f.customer_id, c.customer_name"""
        plan = QueryPlan(
            "regional_customer_ranking",
            f"""WITH totals AS ({totals}), ranked AS (
                    SELECT region, customer_name, revenue, ROW_NUMBER() OVER (
                        PARTITION BY region ORDER BY revenue DESC, customer_name
                    ) AS customer_rank FROM totals
                )
                SELECT region, customer_rank, customer_name, revenue FROM ranked
                WHERE customer_rank <= ? ORDER BY region, customer_rank""",
            [count],
        )
        return self._execute_and_respond(plan, question, sources, provider, logged_question, warning)

    def _respond_without_query(
        self,
        *,
        answer: str,
        status: str,
        provider: str,
        logged_question: str,
        sources: list[RetrievedDocument],
        mode: str,
        data_grounded: bool,
        warning: str | None = None,
    ) -> AssistantResponse:
        request_id = self.repository.audit_ai_query(
            question=logged_question,
            generated_sql=None,
            execution_status=status,
            provider=provider,
        )
        return AssistantResponse(
            answer=answer,
            sql=None,
            parameters=[],
            rows=[],
            source_documents=[item.source for item in sources],
            provider=provider,
            request_id=request_id,
            warning=warning,
            mode=mode,
            data_grounded=data_grounded,
        )

    def _execute_and_respond(
        self,
        plan: QueryPlan,
        question: str,
        sources: list[RetrievedDocument],
        provider: str,
        logged_question: str,
        warning: str | None = None,
        *,
        allow_repair: bool = True,
    ) -> AssistantResponse:
        """Execute a query plan and build a response with optional LLM insight synthesis."""

        try:
            result = self.executor.execute(plan.sql, plan.parameters)
            answer = self._generate_insight(question, plan, result.rows)

            request_id = self.repository.audit_ai_query(
                question=logged_question,
                generated_sql=result.sql,
                execution_status="completed",
                provider=provider,
                row_count=result.row_count,
            )
            return AssistantResponse(
                answer=answer,
                sql=result.sql,
                parameters=result.parameters,
                rows=result.rows,
                source_documents=[item.source for item in sources],
                provider=provider,
                request_id=request_id,
                warning=warning,
            )
        except Exception as error:  # noqa: BLE001
            execution_status = "rejected" if isinstance(error, SQLSafetyError) else "failed"
            clean_error = sanitize_secret_string(str(error))
            if allow_repair and plan.kind == "llm" and self.llm is not None:
                repaired_sql = self._repair_sql(question, plan.sql, clean_error)
                if repaired_sql:
                    repaired_warning = _append_warning(
                        warning,
                        "The initial AI query was rejected and a single safe repair was attempted.",
                    )
                    return self._execute_and_respond(
                        QueryPlan("llm_repaired", repaired_sql, []),
                        question,
                        sources,
                        provider,
                        logged_question,
                        repaired_warning,
                        allow_repair=False,
                    )
            request_id = self.repository.audit_ai_query(
                question=logged_question,
                generated_sql=plan.sql,
                execution_status=execution_status,
                provider=provider,
                error_message=clean_error[:2_000],
            )
            return AssistantResponse(
                answer="I could not complete this calculation. Check which fields are available or ask for a simpler breakdown.",
                data_grounded=False,
                sql=plan.sql,
                parameters=plan.parameters,
                rows=[],
                source_documents=[item.source for item in sources],
                provider=provider,
                request_id=request_id,
                warning=clean_error,
            )

    def _configured_llm(self) -> LLMClient | OllamaClient | None:
        if self.settings.llm_base_url and self.settings.llm_model:
            return LLMClient(
                self.settings.llm_base_url,
                self.settings.llm_model,
                self.settings.llm_api_key,
                timeout_seconds=self.settings.llm_timeout_seconds,
                max_retries=self.settings.llm_max_retries,
                fallback_models=self.settings.llm_fallback_models,
            )
        if self.settings.ollama_base_url and self.settings.ollama_model:
            return OllamaClient(
                self.settings.ollama_base_url,
                self.settings.ollama_model,
                timeout_seconds=self.settings.llm_timeout_seconds,
                max_retries=self.settings.llm_max_retries,
            )
        return None

    def _decision_from_llm(self, question: str, sources: list[RetrievedDocument]) -> ModelDecision:
        """Route sales requests through a typed, live-schema provider contract."""

        if self.llm is None:
            raise RuntimeError("LLM is not configured.")

        safe_question = redact_pii_text(question)
        schema_catalog = self.repository.ai_schema_catalog()
        system = build_sql_router_system_prompt(schema_catalog)
        user_prompt = f"Sales question: {safe_question}"
        context = "\n\n".join(f"[{item.source}]\n{item.text[:500]}" for item in sources)
        if context.strip():
            user_prompt += f"\n\nRelevant business definitions:\n{context}"

        response = self.llm.complete(system, user_prompt)
        try:
            return _parse_model_decision(response)
        except LLMError:
            retry = user_prompt + "\nReturn one valid JSON decision with every required field for its intent."
            return _parse_model_decision(self.llm.complete(system, retry))

    def _repair_sql(self, question: str, sql: str, safe_error: str) -> str | None:
        """Make at most one schema-constrained repair of rejected model SQL."""

        if self.llm is None:
            return None
        try:
            system = build_sql_repair_prompt(
                schema_catalog=self.repository.ai_schema_catalog(),
                question=redact_pii_text(question),
                sql=sanitize_secret_string(sql),
                error=safe_error,
            )
            payload = _parse_json_object(self.llm.complete(system, "Return the corrected JSON only."))
            repaired = payload.get("sql")
            if not isinstance(repaired, str) or not repaired.strip():
                return None
            return repaired.strip()
        except (LLMError, ValueError, TypeError, json.JSONDecodeError):
            logger.warning("LLM SQL repair failed; retaining the original safe failure.")
            return None

    @staticmethod
    def _is_sales_domain_question(question: str) -> bool:
        terms = {
            "sales", "sell", "selling", "seller", "revenue", "profit", "margin", "lead", "prospect",
            "pipeline", "customer", "client", "buyer", "deal", "quota", "pricing", "discount", "upsell",
            "cross-sell", "conversion", "retention", "churn", "product", "order", "invoice", "crm",
            "territory", "account", "commerce", "retail", "campaign",
        }
        tokens = set(re.findall(r"[a-z]+(?:-[a-z]+)?", question.lower()))
        return bool(tokens & terms)

    def _generate_insight(self, question: str, plan: QueryPlan, rows: list[dict[str, Any]]) -> str:
        """Synthesize a business insight from query results, with rule-based fallback."""

        rule_based = self._explain(plan.kind, rows)
        if plan.kind == "regional_customer_ranking" or self.llm is None or not self.settings.ai_synthesize_insights:
            return rule_based

        if not rows:
            return rule_based

        try:
            sample_rows = [mask_record_pii(r, mask_names=True) for r in rows[:12]]
            rows_text = "\n".join(str(row) for row in sample_rows)
            if len(rows) > 12:
                rows_text += f"\n... ({len(rows)} total rows, showing first 12)"

            safe_question = redact_pii_text(question)
            user_prompt = (
                f"Question: {safe_question}\n\n"
                f"SQL executed: {plan.sql}\n\n"
                f"Results ({len(rows)} rows):\n{rows_text}"
            )

            curr_sym = self.repository.active_currency_symbol()
            curr_code = self.repository.active_currency_code()
            insight_prompt = build_insight_system_prompt(curr_sym, curr_code)
            insight = self.llm.complete(insight_prompt, user_prompt)
            return insight.strip() or rule_based
        except LLMError:
            logger.warning("LLM insight synthesis failed, using rule-based explanation.")
            return rule_based

    def _plan_local_query(self, question: str) -> QueryPlan | None:
        """Cover dependable common questions when no provider is reachable."""

        lower = question.lower()
        flexible = self.repository.active_sales_mode() == "flexible"
        # Only claim a total when every requested qualifier is understood.
        request = re.fullmatch(
            r"(?:(?:what (?:is|are|was|were)|show(?: me)?|give me)\s+)?(?:the\s+)?"
            r"(?P<metric>(?:total\s+)?(?:sales|revenue)|(?:kpi\s+)?overview|kpis?)"
            r"(?P<scope>(?:\s+(?:by region|(?:in|for|during) [a-z]+ 20\d{2})){0,2})[?.!]?",
            lower.strip(),
        )
        if request:
            scope = request["scope"]
            period = _question_month(scope)
            months = re.findall(r"(?:in|for|during) ([a-z]+ 20\d{2})", scope)
            if months and (len(months) != 1 or period is None):
                return None
            table = "analytics.flex_sales_reporting" if flexible else "analytics.fact_sales"
            revenue = "revenue" if flexible else "net_revenue"
            date_field = "sales_date" if flexible else "date_key"
            predicate = f" WHERE {date_field} >= ? AND {date_field} < ?" if period else ""
            params = list(period[:2]) if period else []
            if "by region" in scope:
                return QueryPlan("revenue_by_region",
                                 f"SELECT region, SUM({revenue})::DOUBLE AS revenue, COUNT(DISTINCT order_id) AS orders "
                                 f"FROM {table}{predicate} GROUP BY region ORDER BY revenue DESC", params)
            orders = "COUNT(DISTINCT order_id)"
            customers = "COUNT(DISTINCT customer_id)"
            if flexible:
                orders = f"NULLIF({orders}, 0)"
                customers = "NULLIF(COUNT(DISTINCT NULLIF(customer, 'Unknown')), 0)"
            return QueryPlan("overview",
                             f"SELECT SUM({revenue})::DOUBLE AS total_revenue, {orders} AS total_orders, "
                             f"{customers} AS active_customers, AVG({revenue}) AS average_line_value "
                             f"FROM {table}{predicate}", params)
        if flexible:
            return self._plan_flexible_local_query(lower)
        limit_match = re.search(r"top\s+(\d+)", lower)
        if "top" in lower and any(term in lower for term in ("product", "products")):
            limit = min(int(limit_match.group(1)) if limit_match else 5, 25)
            return QueryPlan(
                "top_products",
                """SELECT p.product_name, p.category, SUM(f.net_revenue)::DOUBLE AS revenue,
                          SUM(f.quantity)::BIGINT AS units_sold
                   FROM analytics.fact_sales AS f
                   JOIN analytics.dim_product AS p ON p.product_id = f.product_id
                   GROUP BY p.product_name, p.category ORDER BY revenue DESC LIMIT ?""",
                [limit],
            )
        period = _question_month(lower)
        if ("why" in lower or "decrease" in lower or "increase" in lower or "change" in lower) and period:
            current_start, next_start, previous_start = period
            return QueryPlan(
                "change_drivers",
                """SELECT region,
                          SUM(CASE WHEN date_key >= ? AND date_key < ? THEN net_revenue ELSE 0 END)::DOUBLE AS current_revenue,
                          SUM(CASE WHEN date_key >= ? AND date_key < ? THEN net_revenue ELSE 0 END)::DOUBLE AS previous_revenue,
                          (SUM(CASE WHEN date_key >= ? AND date_key < ? THEN net_revenue ELSE 0 END) -
                           SUM(CASE WHEN date_key >= ? AND date_key < ? THEN net_revenue ELSE 0 END))::DOUBLE AS revenue_change
                   FROM analytics.fact_sales
                   WHERE date_key >= ? AND date_key < ?
                   GROUP BY region ORDER BY revenue_change ASC""",
                [current_start, next_start, previous_start, current_start, current_start, next_start, previous_start, current_start, previous_start, next_start],
            )
        cust_match = re.fullmatch(r"(?:show(?: me)?\s+)?customer\s+(?:id\s*)?(?:=|is|:)?\s*([a-zA-Z0-9_-]+)", lower)
        if cust_match:
            cust_val = cust_match.group(1).strip()
            return QueryPlan(
                "customer_records",
                """SELECT c.customer_id, COALESCE(c.customer_name, 'Unknown') AS customer_name, c.email,
                          COALESCE(c.city, 'Unspecified') AS city, COALESCE(c.region, 'Unspecified') AS region,
                          COALESCE(c.segment, 'Standard') AS segment,
                          COUNT(DISTINCT f.order_id)::BIGINT AS total_orders,
                          COALESCE(SUM(f.net_revenue), 0)::DOUBLE AS total_spent
                   FROM analytics.dim_customer AS c
                   LEFT JOIN analytics.fact_sales AS f ON f.customer_id = c.customer_id
                   WHERE LOWER(c.customer_id) = ? OR LOWER(COALESCE(c.customer_name, 'unknown')) = ?
                   GROUP BY c.customer_id, c.customer_name, c.email, c.city, c.region, c.segment
                   LIMIT 25""",
                [cust_val, cust_val],
            )
        ord_match = re.fullmatch(r"(?:show(?: me)?\s+)?order\s+(?:id\s*)?(?:=|is|:)?\s*([a-zA-Z0-9_-]+)", lower)
        if ord_match:
            ord_val = ord_match.group(1).strip()
            return QueryPlan(
                "order_records",
                """SELECT f.order_id, f.date_key AS order_date, f.customer_id, p.product_name,
                          f.quantity, f.unit_price, f.net_revenue, f.status
                   FROM analytics.fact_sales AS f
                   JOIN analytics.dim_product AS p ON p.product_id = f.product_id
                   WHERE LOWER(f.order_id) = ?
                   LIMIT 25""",
                [ord_val],
            )
        return None

    def _plan_flexible_local_query(self, lower: str) -> QueryPlan | None:
        profile = self.repository.flexible_sales_profile() or {}
        mapping = profile.get("semantic_mapping", {})
        limit_match = re.search(r"top\s+(\d+)", lower)
        if "top" in lower and any(term in lower for term in ("product", "products", "item", "items")):
            limit = min(int(limit_match.group(1)) if limit_match else 5, 25)
            return QueryPlan(
                "top_products",
                """SELECT product AS product_name, category, SUM(revenue)::DOUBLE AS revenue,
                          SUM(quantity)::DOUBLE AS units_sold
                   FROM analytics.flex_sales_reporting
                   WHERE product IS NOT NULL
                   GROUP BY product, category ORDER BY revenue DESC LIMIT ?""",
                [limit],
            )
        period = _question_month(lower)
        if (
            "sales_date" in mapping
            and ("why" in lower or "decrease" in lower or "increase" in lower or "change" in lower)
            and period
        ):
            current_start, next_start, previous_start = period
            return QueryPlan(
                "change_drivers",
                """SELECT COALESCE(region, 'Unspecified') AS region,
                          SUM(CASE WHEN sales_date >= ? AND sales_date < ? THEN revenue ELSE 0 END)::DOUBLE AS current_revenue,
                          SUM(CASE WHEN sales_date >= ? AND sales_date < ? THEN revenue ELSE 0 END)::DOUBLE AS previous_revenue,
                          (SUM(CASE WHEN sales_date >= ? AND sales_date < ? THEN revenue ELSE 0 END) -
                           SUM(CASE WHEN sales_date >= ? AND sales_date < ? THEN revenue ELSE 0 END))::DOUBLE AS revenue_change
                   FROM analytics.flex_sales_reporting
                   WHERE sales_date >= ? AND sales_date < ?
                   GROUP BY COALESCE(region, 'Unspecified') ORDER BY revenue_change ASC""",
                [
                    current_start, next_start, previous_start, current_start,
                    current_start, next_start, previous_start, current_start,
                    previous_start, next_start,
                ],
            )
        cust_match = re.fullmatch(r"(?:show(?: me)?\s+)?customer\s+(?:id\s*)?(?:=|is|:)?\s*([a-zA-Z0-9_-]+)", lower)
        if cust_match:
            cust_val = cust_match.group(1).strip()
            return QueryPlan(
                "customer_records",
                """SELECT COALESCE(customer, 'Unknown') AS customer, COALESCE(product, 'Unknown Product') AS product,
                          COALESCE(category, 'Unspecified') AS category, COALESCE(region, 'Unspecified') AS region,
                          sales_date, order_id, revenue, COALESCE(status, 'completed') AS status
                   FROM analytics.flex_sales_reporting
                   WHERE LOWER(COALESCE(customer, 'unknown')) = ?
                   LIMIT 25""",
                [cust_val],
            )
        ord_match = re.fullmatch(r"(?:show(?: me)?\s+)?order\s+(?:id\s*)?(?:=|is|:)?\s*([a-zA-Z0-9_-]+)", lower)
        if ord_match:
            ord_val = ord_match.group(1).strip()
            return QueryPlan(
                "order_records",
                """SELECT order_id, sales_date, customer, product, category, quantity, unit_price, revenue, status
                   FROM analytics.flex_sales_reporting
                   WHERE LOWER(order_id) = ?
                   LIMIT 25""",
                [ord_val],
            )
        return None

    def _explain(self, kind: str, rows: list[dict[str, Any]]) -> str:
        if kind == "regional_customer_ranking":
            if not rows:
                return "No customers with reported revenue were found for this ranking."
            answer = "Customers are ranked within each region by total net revenue, highest first."
            first = rows[0]
            if first.get("customer_name"):
                symbol = self.repository.active_currency_symbol()
                answer += f" In {first['region']}, {first['customer_name']} leads with {symbol}{first['revenue']:,.2f}."
            elif "customer_name" not in first:
                answer += " Customer names are hidden for this upload."
            if len(rows) == self.executor.maximum_rows:
                answer += f" Showing the first {len(rows)} rows."
            return answer
        if not rows:
            return "No sales records matched this query in the active dataset. Check the date range, filters, and reporting currency."
        if kind in {"llm", "llm_repaired"}:
            first = rows[0]
            values = ", ".join(
                f"{field.replace('_', ' ')}: {value if value is not None else 'unavailable'}"
                for field, value in first.items()
            )
            return values if len(rows) == 1 else f"First result — {values}. See all {len(rows)} returned rows below."
        curr_sym = self.repository.active_currency_symbol()
        if kind == "business_metric":
            label, amount = next(iter(rows[0].items()))
            value = "Unavailable" if amount is None else f"{curr_sym}{amount:,.2f}"
            return f"{label.replace('_', ' ').capitalize()}: {value}."
        if kind == "overview":
            row = rows[0]
            if row["total_revenue"] is None:
                return "No recognized rows have a revenue amount in this currency."
            orders = format(row["total_orders"], ",") if row["total_orders"] is not None else "unavailable"
            customers = format(row["active_customers"], ",") if row["active_customers"] is not None else "unavailable"
            return (
                f"Trusted warehouse overview: revenue is {curr_sym}{row['total_revenue']:,.2f} · "
                f"completed orders: {orders}; active customers: {customers}."
            )
        if kind == "top_products":
            first = rows[0]
            if not first.get("product_name"):
                return f"The top product has revenue of {curr_sym}{first['revenue']:,.2f}."
            return f"The top product is {first['product_name']} with revenue of {curr_sym}{first['revenue']:,.2f}."
        if kind == "revenue_by_region":
            return f"Revenue by region ({curr_sym}) is shown below, ordered from highest to lowest trusted warehouse revenue."
        if kind == "customer_records":
            cust_name = rows[0].get("customer") or rows[0].get("customer_name") or "customer"
            return f"Found {len(rows)} matching record(s) for customer {cust_name} in the active warehouse."
        if kind == "order_records":
            ord_id = rows[0].get("order_id") or "specified order"
            return f"Found {len(rows)} matching line item(s) for order {ord_id} in the active warehouse."
        if kind == "change_drivers":
            total_current = sum(float(row["current_revenue"]) for row in rows)
            total_previous = sum(float(row["previous_revenue"]) for row in rows)
            change = total_current - total_previous
            percent = (100 * change / total_previous) if total_previous else 0
            direction = "decreased" if change < 0 else "increased"
            biggest = (
                min(rows, key=lambda row: float(row["revenue_change"]))
                if change < 0
                else max(rows, key=lambda row: float(row["revenue_change"]))
            )
            return (
                f"Revenue {direction} by {abs(percent):.1f}% month-over-month. "
                f"The largest regional driver was {biggest['region']} with a change of {curr_sym}{biggest['revenue_change']:,.2f}."
            )
        return f"The approved query returned {len(rows)} row(s) from the warehouse."


def _parse_json_object(raw: str) -> dict[str, Any]:
    """Parse structured JSON from model output, handling potential markdown fences."""

    candidate = raw.strip()
    try:
        payload = json.loads(candidate)
        if isinstance(payload, dict):
            return payload
    except (json.JSONDecodeError, TypeError):
        pass

    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", candidate, re.DOTALL)
    if fence_match:
        try:
            payload = json.loads(fence_match.group(1).strip())
            if isinstance(payload, dict):
                return payload
        except (json.JSONDecodeError, TypeError):
            pass

    first_brace = candidate.find("{")
    last_brace = candidate.rfind("}")
    if first_brace != -1 and last_brace > first_brace:
        snippet = candidate[first_brace : last_brace + 1].strip()
        try:
            payload = json.loads(snippet)
            if isinstance(payload, dict):
                return payload
        except (json.JSONDecodeError, TypeError):
            pass

    raise LLMError("The AI returned malformed structured output.")


def _parse_model_decision(raw: str) -> ModelDecision:
    payload = _parse_json_object(raw)
    intent = str(payload.get("intent", "")).strip().lower()
    if intent == "regional_customer_ranking":
        count = payload.get("count")
        if type(count) is not int or not 1 <= count <= 200:
            raise LLMError("The AI returned an invalid ranking count.")
        return ModelDecision(intent=intent, count=count)
    if intent not in {"warehouse_query", "sales_guidance", "clarify", "out_of_scope"}:
        raise LLMError("The AI returned an unsupported request intent.")
    sql = payload.get("sql")
    answer = payload.get("answer")
    if sql is not None and (not isinstance(sql, str) or len(sql) > 12_000):
        raise LLMError("The AI returned an invalid SQL field.")
    if intent == "warehouse_query" and not (sql and sql.strip()):
        raise LLMError("The AI marked this as a data query but did not return SQL.")
    if answer is not None and (not isinstance(answer, str) or len(answer) > 4_000):
        raise LLMError("The AI returned an invalid answer field.")
    return ModelDecision(intent=intent, sql=sql.strip() if isinstance(sql, str) else None, answer=answer.strip() if isinstance(answer, str) else None)


def _append_warning(current: str | None, additional: str) -> str:
    return f"{current} {additional}" if current else additional


def _question_month(question: str) -> tuple[str, str, str] | None:
    match = re.search(
        r"\b(" + "|".join(calendar.month_name[1:]) + r")\s*(20\d{2})?\b",
        question,
        re.IGNORECASE,
    )
    if not match:
        return None
    month = list(calendar.month_name).index(match.group(1).title())
    if not match.group(2):
        return None
    year = int(match.group(2))
    current = date(year, month, 1)
    next_month = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    previous = date(year - 1, 12, 1) if month == 1 else date(year, month - 1, 1)
    return current.isoformat(), next_month.isoformat(), previous.isoformat()
