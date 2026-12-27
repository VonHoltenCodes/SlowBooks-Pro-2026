# Employee weekly timesheets

Employees open their existing employee portal link and choose **Timesheets**. The grid begins on Monday. Add a row for each customer, optional job and service/labor item, enter decimal hours for each day, mark client work billable if appropriate, and add a description. Internal hours have no customer and are nonbillable. Save draft or submit all rows together. The grid shows other native time read-only; imported historical time is displayed separately and excluded from the weekly totals and any new pay run.

An administrator opens **HR → Time Entries → Weekly Review**, chooses an employee and week, and approves or returns it with a reason. The employee can edit returned weeks and resubmit. Approval uses existing overtime/union-rule machinery; review the resulting regular/overtime categories before paying. A mixed week whose staff-entered split is inconsistent with the overtime rules must be resolved before approval; union workweeks that overlap other entries also require payroll review. Employee time is not job-costed before weekly approval. The week cannot be modified in the portal once any time is linked to a pay run or job cost. No invoice or ledger entry is created by saving or submitting time.

**Hours Report** on the Time Entries page groups hours by employee, customer, work type, status, and historical/native origin, with billable and nonbillable hours and CSV export. Customer billing from time is outside this phase.

## API and permissions

- `/portal/timesheets` and `GET /portal/timesheets/data?week=YYYY-MM-DD` use the existing employee cookie; POST the same data path with `X-Timesheet-Request: 1`, JSON, the displayed `version` and up to 100 rows of seven decimal hour values. The server resolves the employee from the cookie. The active company's customer/job/service choices expose IDs and names only. No pay rate, billing rate or customer balance is included. Portal pages and data are no-store; all writes are validated and attributed to the employee.
- Administrator review: `GET /api/time-entries/weekly?employee_id=…&week=…`, `POST /api/time-entries/weekly/review` with employee, week, snapshot version, `approve`, and return reason if returning. Individual time-entry mutation routes cannot bypass the weekly workflow. Versions prevent overwriting concurrent edits; week saves and reviews serialize per employee.
- Administrator report: `GET /api/time-entries/hours-report?start=…&end=…&status=approved&csv_export=true` (`status` and `csv_export` optional).
- Native time entry create/update now accepts `customer_id`, `work_type_id`, `billable`; historical import labels remain unchanged. The migration adds nullable references and default-false flags to existing rows, not a new payroll source.
