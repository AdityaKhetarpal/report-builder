# Report Builder

Turn a settings file and SQL queries into a checked, formatted Excel report, on a schedule.

**[Try it in your browser](https://report-builder-ak.vercel.app)** · [Settings guide](docs/settings.md) · [Requirements](docs/requirements.md)

You describe the report once: which queries to run, how the columns should look, and what has to be
true about the numbers. Then one command fills in last month's dates, runs the queries, checks the
results and writes the workbook. If a check fails, no file is written, so a wrong report is not sent.

## Make your first report

You need Python 3.11 or newer.

```sh
pip install git+https://github.com/AdityaKhetarpal/report-builder
report-builder init my-report
report-builder run my-report/report.toml
```

`init` creates a working example: a made-up chain of tea shops with its own small database. The last
command prints each check and then the path of the Excel file:

```
Passed   Stores: store is never repeated. 5 different values.
Passed   Stores: sales is never missing. 5 values present.
Passed   Stores: Total sales matches a second query. Both say 748,970.
...
Wrote my-report/output/chai-junction-2026-11.xlsx
```

## Make it yours

Open `my-report/report.toml`. A report is a data source, some values, and a list of sheets:

```toml
title = "Monthly sales"
output = "output/sales-{month_start:%Y-%m}.xlsx"

[source]
type = "sqlite"              # or "postgres", or "csv" for a folder of CSV files
path = "shop.db"

[params]
month_start = "@last_month_start"
month_end = "@last_month_end"

[[sheets]]
name = "Stores"
query = "queries/stores.sql"
total = ["sales"]
chart = { type = "bar", x = "store", y = "sales", title = "Sales by store" }

[sheets.columns]
sales = { title = "Sales", format = "inr" }

[[sheets.checks]]
type = "matches"             # the total has to equal a second, separate query
column = "sales"
query = "queries/check_sales.sql"
```

The SQL uses the values by name:

```sql
SELECT store, SUM(amount) AS sales
FROM orders
WHERE ordered_on BETWEEN :month_start AND :month_end
GROUP BY store
```

Every setting is in the [settings guide](docs/settings.md).

## The checks

| Check | Fails when |
|---|---|
| `not_empty` | the query returned nothing |
| `rows` | there are too few or too many rows |
| `not_null` | a value is missing |
| `unique` | something is listed twice |
| `range` | a number is too low or too high |
| `allowed` | a value is not on your list |
| `matches` | the column's total differs from a second query |

`matches` is the most useful one. When a join accidentally repeats rows, the sheet still looks fine
but the money is counted twice. A second query without that join shows the difference.

Add `level = "warning"` to make the report anyway and show the problem on its Checks sheet.

### What they catch in the example

The [website](https://report-builder-ak.vercel.app) runs the example for December 2026 in four states.
`site/check.mjs` repeats these runs and checks the results.

| What happened | Sales on the Stores sheet | Result |
|---|---|---|
| Nothing unusual | ₹7,36,040 | Report made, 8 of 8 checks passed |
| One store has two managers, and the query joins to them | ₹9,11,725 | Stopped: ₹1,75,685 too much |
| A week of orders did not arrive | not sent | Stopped: 24 days of sales instead of 28 or more |
| One store sold less than half its target | correct, but low | Report made with 1 warning |

## Run it on a schedule

Add this to the settings file:

```toml
[schedule]
every = "month"              # or "week", or "day"
day = 1
at = "08:00"
timezone = "Asia/Kolkata"
```

Then have the computer run `report-builder due` often. It makes only the reports that are due.

**Mac or Linux:** run `crontab -e` and add

```
*/10 * * * * /full/path/to/report-builder due /full/path/to/my-report
```

**Windows:** in a Command Prompt,

```
schtasks /create /sc minute /mo 10 /tn "Reports" /tr "C:\path\to\report-builder.exe due C:\path\to\my-report"
```

**Or** leave `report-builder watch my-report` running in a window.

- The first time, `due` makes the most recent report straight away, so you can see that it works.
- If the computer was off on the 1st, the report is made when it is back on, with the dates it should
  have had.
- A report that fails is tried three times, then left until its next due date.

## Test the SQL

Checks look at real results. Tests check the query itself, on a few rows where you know the answer:

```sh
report-builder test my-report/report.toml
```

The example's test, in `my-report/tests/stores.toml`, has orders on the first and last day of the
month, one from the day before, one from the day after, and a refund. It works for SQLite and CSV sources.

## All commands

| Command | What it does |
|---|---|
| `report-builder init FOLDER` | Create a working example |
| `report-builder run FILE` | Make one report now |
| `report-builder run FILE --date 2026-07-01` | Make it as if today were 1 July |
| `report-builder run FILE --dry-run` | Run the queries and checks, write nothing |
| `report-builder test FILE` | Test the SQL on made-up rows |
| `report-builder due PATH...` | Make every report that is due |
| `report-builder watch PATH...` | Stay running and do that every few minutes |

Exit codes: `0` worked, `1` a check or test failed, `2` something needs fixing in the setup.

From Python: `report_builder.run(report_builder.load("report.toml"))`.

## Good to know

- **Your data is only read.** SQLite files are opened read-only and PostgreSQL runs in a read-only
  transaction.
- **Values are never pasted into the SQL.** They go to the database separately.
- **Settings files are trusted.** They hold SQL that runs on your database, so only run ones you
  would run by hand.
- **Text stays text.** A customer called `=1+1` is not turned into a formula, and an 18-digit account
  number keeps all its digits.
- **Rupee format.** `inr` shows ₹1,23,45,678. Excel's formats allow only two size rules, so negative
  amounts beyond one lakh show western commas instead.
- **It does not send email.** Write to a shared or synced folder if others need the file.

## How it was built

The [requirements and user stories](docs/requirements.md) were written before the code. Each one has
a number, the tests name the numbers they cover, and a test fails if one is left out. The tests run
on Python 3.11 to 3.14, on Linux and Windows, and against a real PostgreSQL.

People have not tested it yet. The [plan for that](docs/user-testing.md) is ready.

To work on it:

```sh
git clone https://github.com/AdityaKhetarpal/report-builder && cd report-builder
pip install -e '.[dev,postgres]'
pytest
```

The website is in `site/`. `npm run build --prefix site` builds it into `web/`, using this package
running in [Pyodide](https://pyodide.org), which is Python for browsers.

MIT licence.
