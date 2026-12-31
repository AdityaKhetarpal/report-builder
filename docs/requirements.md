# Requirements

Written before the code. Each requirement has a number, and the tests say which numbers they
cover. `tests/test_requirements.py` fails if a requirement has no test.

## The problem

An analyst sends the same Excel report every month. They open the database, paste in last month's
dates, run four queries, copy the results into a workbook, fix the number formats, add a total row
and send it. It takes a morning, and three things go wrong:

- a date is left on the old month,
- a join doubles some rows and nobody notices until a manager does,
- the analyst is on leave and the report does not go out.

## Who it is for

| Person | What they do |
|---|---|
| **Asha, the analyst** | Writes SQL. Can edit a text file and run a command. Does not want to maintain a Python script. |
| **Vikram, the manager** | Opens the Excel file on a laptop or phone. Never sees the tool. |
| **Neha, who covers for Asha** | Has to run the report from the README while Asha is away. |

These three are invented, to keep the stories concrete. They are not testers or customers.

## User stories and what "done" means

### 1. Set up a report without writing Python

> As Asha, I want to describe a report in one settings file, so that I only have to look after SQL.

- **R1** One command creates a working example, with sample data, that produces a report straight away.
- **R2** A report is described by one settings file plus SQL. No Python is needed.
- **R3** A mistake in the settings file is reported in plain words, with the place it is in and the
  closest valid name. The user never sees a Python traceback for their own mistake.
- **R4** Reports can read from SQLite, PostgreSQL or a folder of CSV files.

### 2. Never send last month's dates again

> As Asha, I want the dates filled in for me, so that I cannot forget to change one.

- **R5** Settings can use named dates such as `@last_month_start`, worked out from the report date.
- **R6** Values are passed to the database separately from the SQL, never pasted into it.
- **R7** Any past report can be made again by giving its date.

### 3. Do not send a wrong report

> As Asha, I want the numbers checked before the file is made, so that a manager is not the one who
> finds the mistake.

- **R8** Each sheet can have checks: row counts, missing values, duplicates, ranges, allowed values,
  and a total that must match a second, separate query.
- **R9** If a check fails, no file is written, and the last good file is left as it was.
- **R10** A check can be set to warn instead. The report is made and the warning is shown inside it.
- **R11** Every report has a Checks sheet that says what was checked and the result.
- **R12** A report can never change the data it reads.
- **R13** The SQL itself can be tested on a few made-up rows where the right answer is known.

### 4. Open a file that looks finished

> As Vikram, I want a tidy workbook, so that I can read it without fixing it first.

- **R14** Columns have readable titles, sensible widths and proper formats: Indian rupees with lakh
  and crore commas, percentages, whole numbers and real Excel dates.
- **R15** Sheets can have a total row and a chart. Header rows stay in view when scrolling.
- **R16** Text from the database is always written as text, so a customer called `=1+1` or an
  18-digit account number arrives unchanged.

### 5. Have it run by itself

> As Neha, I want the report to go out when Asha is away, so that nobody has to remember it.

- **R17** A report can be due every day, week or month, at a time in a named time zone.
- **R18** If the computer was off when a report was due, it is made at the next chance, with the
  dates it should have had.
- **R19** A report that fails is tried again a limited number of times, and one failing report does
  not stop the others.
- **R20** The command's exit code says what happened: made, stopped by a check, or a setup problem.

## Left out on purpose

- **Sending email.** Mail servers and passwords are a project of their own. The tool writes a file
  to a folder, which can be a shared or synced one.
- **A web screen for editing reports.** The settings file is the interface.
- **Filling in an existing Excel template.** Useful, but it needs a different way of writing files.
- **Pivot tables.** The SQL already does the grouping.
