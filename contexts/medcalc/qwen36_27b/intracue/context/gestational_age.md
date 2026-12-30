# Gestational age and conception date from LMP

Triggers: gestational age, estimated conception date, estimated date of conception, conception from LMP, LMP, last menstrual period, weeks and days pregnant.

- Calculate elapsed calendar days from the first day of the last menstrual period to the requested current date. Do not add the usual two-week conception offset; LMP dating already uses the first day of the period.
- Divide elapsed days by 7: the whole-number quotient is completed weeks and the remainder is days. Use actual calendar month lengths and leap years, and do not count both endpoint dates.
- Return the requested tuple, such as `(29 weeks, 5 days)`, and end with a standalone `Answer: <value>` line.

## Estimated date of conception

- For the usual 28-day-cycle estimate, add 14 calendar days to the first day of the LMP. This is the conception/ovulation estimate, distinct from elapsed gestational age and from the estimated due date.
- If cycle length or ovulation timing is provided, use that information to adjust the estimate rather than assuming a 28-day cycle. Do date arithmetic with actual calendar days.
- Format the date as requested and end with a standalone `Answer: <date>` line.

## Estimated due date (Naegele's Rule)

- For a 28-day cycle, calculate EDD as the calendar date 280 days after the first day of the LMP. When a cycle length is provided, adjust by `cycle length − 28` days: `EDD = LMP + 280 days + (cycle length − 28 days)`.
- Do date arithmetic using actual calendar days, including leap years. This avoids discrepancies from adding/subtracting calendar months.
- Format the date as requested and end with a standalone `Answer: <date>` line.
