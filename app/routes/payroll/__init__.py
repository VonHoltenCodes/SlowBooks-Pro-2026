from app.routes.payroll._router import router  # noqa: F401
from app.routes.payroll import states  # noqa: F401  static path: before /{run_id}
from app.routes.payroll import opening  # noqa: F401  static paths: before /{run_id}
from app.routes.payroll import earnings_types  # noqa: F401  before /{run_id}
from app.routes.payroll import register  # noqa: F401  static path: before /{run_id}
from app.routes.payroll import stub_emails  # noqa: F401  static paths: before /{run_id}
from app.routes.payroll import runs  # noqa: F401  registers routes
from app.routes.payroll import exports  # noqa: F401  registers routes
from app.routes.payroll import tax_forms  # noqa: F401  registers routes
from app.routes.payroll.ytd import employee_ytd  # noqa: F401  used by employees.py
from app.routes.payroll.opening import (  # noqa: F401  /api/employees/{id}/opening-ytd
    employee_router as opening_employee_router,
)
