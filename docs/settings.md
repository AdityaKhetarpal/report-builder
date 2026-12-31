# Settings guide

A report is one [TOML](https://toml.io) file. Paths in it are relative to the file's own folder.
A misspelt setting stops the run with a message, so nothing is silently ignored.

## Top of the file

| Setting | Meaning |
|---|---|
| `title` | The report's name. Shown at the top of every sheet. |
| `output` | Where to write the file. Use `{name}` for a param, and `{name:%Y-%m}` to format a date. |

## `[source]`

| `type` | Also needs |
|---|---|
| `"sqlite"` | `path`, the database file |
| `"csv"` | `path`, a folder. Each `sales.csv` becomes a table called `sales`, queried with SQLite's SQL. |
| `"postgres"` | `url_env`, the **name** of an environment variable that holds the database URL. This keeps the password out of the file. Install with `pip install 'psycopg[binary]'`. |

In a CSV file the first line holds the column names. Empty values become NULL. A column is numeric
only if every value is a plain number, so codes such as `00123` keep their zeros.

## `[params]`

Values for the queries. Write `:name` in the SQL. A value can be text, a number, a date such as
`2026-12-31`, or one of these dates, worked out from the day the report is for:

| | |
|---|---|
| Days | `@today` `@yesterday` |
| Weeks, from Monday | `@week_start` `@week_end` `@last_week_start` `@last_week_end` |
| Months | `@month_start` `@month_end` `@last_month_start` `@last_month_end` |
| Years | `@year_start` `@financial_year_start` (1 April) |

Replace one for a single run with `--param name=value`.

If your date column also holds a time, `BETWEEN :month_start AND :month_end` leaves out most of the
last day. Use `>= :month_start AND < :next_month_start` with `next_month_start = "@month_start"`.

## `[schedule]`

| Setting | Meaning |
|---|---|
| `every` | `"day"`, `"week"` or `"month"` |
| `day` | For a week, `"monday"` to `"sunday"`. For a month, `1` to `28` or `"last"`. |
| `at` | The time, such as `"08:00"` |
| `timezone` | Such as `"Asia/Kolkata"` |

## `[[sheets]]`

One section for each sheet, in order.

| Setting | Meaning |
|---|---|
| `name` | The tab's name, up to 31 characters |
| `query` or `sql` | A `.sql` file, or the SQL itself |
| `note` | A line of text under the title |
| `total` | Columns to add up in a total row, such as `["orders", "sales"]` |
| `chart` | `{ type = "bar", x = "store", y = "sales", title = "Sales by store" }`. Types: `bar`, `column`, `line`. |

## `[sheets.columns]`

`column_name = { title = "Shown as", format = "inr", width = 20 }`. All three are optional.

| `format` | Looks like |
|---|---|
| `text` | as it is |
| `integer` | 12,345 |
| `number` | 12,345.67 |
| `inr` | ₹1,23,45,678 |
| `percent` | 25.6% (from 0.256) |
| `date` | 31 Dec 2026 |
| `datetime` | 31 Dec 2026 08:00 |

Without a format, the tool picks one from the values. SQLite keeps dates as text, so set `date` there.

## `[[sheets.checks]]`

| `type` | Settings |
|---|---|
| `not_empty` | |
| `rows` | `min`, `max` or both |
| `not_null` | `column` |
| `unique` | `columns`, a list. The combination must not repeat. |
| `range` | `column`, with `min`, `max` or both. Empty values are skipped. |
| `allowed` | `column` and `values`, a list. Empty values are skipped. |
| `matches` | `column`, and `query` or `sql` that returns one number. `tolerance` defaults to 0.005. |

Every check takes `level = "error"` (the default, no file is written) or `"warning"`.

## Tests

Files in a `tests` folder next to the settings file:

```toml
[[test]]
name = "Leaves out refunds"
sheet = "Stores"
params = { month_start = 2026-06-01, month_end = 2026-06-30 }
expect = [{ store = "Delhi", sales = 80 }]

[test.given]
orders = [
    { id = 1, store = "Delhi", ordered_on = 2026-06-01, amount = 80, status = "paid" },
    { id = 2, store = "Delhi", ordered_on = 2026-06-02, amount = 50, status = "refunded" },
]
```

The tables get the same columns as your real ones. Columns you leave out are NULL, and `expect` only
compares the columns you list. Rows are compared in order.
