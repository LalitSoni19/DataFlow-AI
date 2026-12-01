"""Interactive SQL explorer for the curated analytics warehouse."""

from __future__ import annotations

import sys
from pathlib import Path

_current = Path(__file__).resolve().parent
PROJECT_ROOT = _current.parent.parent
for _parent in [_current, *_current.parents]:
    _src = _parent / "src"
    if _src.is_dir() and (_src / "dataflow_ai").is_dir():
        PROJECT_ROOT = _parent
        if str(_src) not in sys.path:
            sys.path.insert(0, str(_src))
        if str(_parent) not in sys.path:
            sys.path.insert(0, str(_parent))
        break

import csv
import io

import streamlit as st
from streamlit_app.visibility import DisplayPolicy

from dataflow_ai.query_templates import query_templates
from dataflow_ai.ai.sql_guard import SafeSQLExecutor, SQLSafetyError

try:
    from streamlit_app.components import ensure_demo_data, get_repository, page_heading
except ModuleNotFoundError:
    from components import ensure_demo_data, get_repository, page_heading  # type: ignore[no-redef]

page_heading("SQL explorer", "Start with a query template or write a SELECT statement to explore your data.")

if ensure_demo_data():
    repository = get_repository()
    policy = DisplayPolicy(repository)

    is_flexible = repository.active_sales_mode() == "flexible"

    with st.expander("📋 Approved analytics tables & available columns", expanded=False):
        metadata = repository.table_metadata()
        for item in metadata:
            tbl = item['table']
            st.markdown(f"**`{tbl}`** — {item['description']}")
            try:
                tbl_name = tbl.rsplit(".", 1)[-1]
                cols = [
                    r["column_name"]
                    for r in repository.fetch_all(
                        "SELECT column_name FROM information_schema.columns WHERE table_name = ? ORDER BY ordinal_position",
                        [tbl_name],
                    )
                ]
                cols = [name for name in cols if policy.visible(name, tbl_name)]
                if cols:
                    st.caption("📌 Columns: " + ", ".join(f"`{c}`" for c in cols))
            except Exception:
                pass

    template_options = query_templates(is_flexible)

    selected_template = st.selectbox("💡 Quick query templates", list(template_options.keys()))
    default_query = template_options[selected_template]

    limit_col, run_col, _ = st.columns([2, 2, 4])
    row_limit = limit_col.selectbox("Max rows limit", [50, 100, 200, 500, 1000], index=2)
    run_clicked = run_col.button("▶ Run Query", type="primary")

    sql_input = st.text_area(
        "SQL Query",
        value=default_query,
        height=160,
        help="Write a SELECT query against the approved analytics tables. Table names without 'analytics.' prefix are automatically resolved.",
    )

    if run_clicked and sql_input.strip():
        executor = SafeSQLExecutor(repository, maximum_rows=row_limit, display_policy=policy)
        try:
            with st.spinner("Executing query..."):
                result = executor.execute(sql_input)

            st.success(f"Query returned {result.row_count} row(s) in {result.executed_at}")

            if result.rows and any(result.rows):
                st.subheader("Results")
                st.dataframe(result.rows, width="stretch", hide_index=True)

                csv_buffer = io.StringIO()
                if result.rows and any(result.rows):
                    writer = csv.DictWriter(csv_buffer, fieldnames=result.columns)
                    writer.writeheader()
                    writer.writerows(result.rows)
                st.download_button(
                    "📥 Download as CSV",
                    csv_buffer.getvalue(),
                    file_name="query_results.csv",
                    mime="text/csv",
                )
            else:
                st.info("The query returned no rows.")

        except SQLSafetyError as error:
            st.error("Choose an approved table and reporting fields.")
        except Exception as error:  # noqa: BLE001
            st.error("The query could not be run. Check the available reporting fields.")

    elif run_clicked:
        st.warning("Please enter a SQL query before running.")
