def query_templates(is_flexible: bool) -> dict[str, str]:
    if is_flexible:
        return {
            "Canonical Sales Fact (flex_sales_reporting)": (
                "SELECT customer, product, category, region, sales_date, revenue, status\n"
                "FROM flex_sales_reporting\n"
                "LIMIT 50"
            ),
            "Raw Ingested Data (sales_upload)": (
                "SELECT *\n"
                "FROM sales_upload\n"
                "LIMIT 50"
            ),
            "Revenue by Category (flex_sales_reporting)": (
                "SELECT category, SUM(revenue) AS total_revenue\n"
                "FROM flex_sales_reporting\n"
                "GROUP BY category\n"
                "ORDER BY total_revenue DESC"
            ),
            "Top Customers by Spend (flex_sales_reporting)": (
                "SELECT customer, SUM(revenue) AS total_spent\n"
                "FROM flex_sales_reporting\n"
                "GROUP BY customer\n"
                "ORDER BY total_spent DESC\n"
                "LIMIT 20"
            ),
        }
    else:
        return {
            "Sales by Region (fact_sales)": (
                "SELECT region, SUM(net_revenue) AS total_sales\n"
                "FROM fact_sales\n"
                "GROUP BY region\n"
                "ORDER BY total_sales DESC"
            ),
            "Top Products by Revenue (fact_sales)": (
                "SELECT p.product_name, p.category, SUM(f.net_revenue) AS total_revenue\n"
                "FROM fact_sales f\n"
                "JOIN dim_product p ON p.product_id = f.product_id\n"
                "GROUP BY p.product_name, p.category\n"
                "ORDER BY total_revenue DESC\n"
                "LIMIT 20"
            ),
            "Top Customers by Purchasing (fact_sales)": (
                "SELECT c.customer_name, c.region, SUM(f.net_revenue) AS total_spent\n"
                "FROM fact_sales f\n"
                "JOIN dim_customer c ON c.customer_id = f.customer_id\n"
                "GROUP BY c.customer_name, c.region\n"
                "ORDER BY total_spent DESC\n"
                "LIMIT 20"
            ),
        }
