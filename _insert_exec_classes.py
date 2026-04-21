"""Helper script to insert IRExecSqlStatement and IRExecCicsStatement into models.py."""
import re

with open('ir-schema/ir_schema/models.py', 'r') as f:
    content = f.read()

# The marker we'll insert before
marker = '# =============================================================================\n# CONTROL FLOW MODEL\n# ============================================================================='

new_classes = '''
class IRExecSqlStatement(IRStatement):
    """EXEC SQL statement with SQL context."""

    def __init__(self, sql_text: str):
        super().__init__(stmt_type=IRStatementType.EXEC_SQL)
        self.sql_text = sql_text
        self.sql_context: Optional[IRSqlContext] = None


class IRExecCicsStatement(IRStatement):
    """EXEC CICS statement with CICS context."""

    def __init__(self, command: str):
        super().__init__(stmt_type=IRStatementType.EXEC_CICS)
        self.command = command
        self.cics_context: Optional[IRCicsContext] = None


'''

if marker in content:
    content = content.replace(marker, new_classes + marker, 1)
    with open('ir-schema/ir_schema/models.py', 'w') as f:
        f.write(content)
    print('SUCCESS: Classes inserted')
else:
    print('ERROR: Could not find CONTROL FLOW MODEL marker')
