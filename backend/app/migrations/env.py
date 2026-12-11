from alembic import context

from app.config import get_settings
from app.database import get_engine
from app.logs import configure_logging
from app.models import Base

# Only from the command line: tests keep their own logging.
if context.config.cmd_opts is not None:
    configure_logging(get_settings().log_level)

with get_engine().connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
