; Tree-sitter Query for COBOL IF Statements
; Captures IF blocks with condition, body, and optional else body
; Note: Tree-sitter queries work on the CST structure where siblings are flat

; Primary query: Capture IF header with condition
(if_header) @if_header

; Capture condition expression (usually inside if_header or as sibling)
; Adjust based on your actual grammar structure
(if_header
  (condition) @condition
)

; Alternative: condition might be a direct child
(if_header
  (_) @condition
  (#not-match? @condition "if|IF|then|THEN")
)

; Capture else header
(else_header) @else_header

; Capture end_if marker
(end_if) @end_if

; Capture body statements (these are siblings after if_header)
; Note: Tree-sitter queries can't directly capture "all nodes between X and Y"
; We'll need to process this in Python by finding siblings

; Capture common statement types that appear in IF bodies
(performstatementcallproc) @body_statement
(moveStatement) @body_statement
(computeStatement) @body_statement
(addStatement) @body_statement
(subtractStatement) @body_statement
(multiplyStatement) @body_statement
(divideStatement) @body_statement
(displayStatement) @body_statement
(acceptStatement) @body_statement
(evaluateStatement) @body_statement

; Note: The actual grouping of body statements into IF blocks
; must be done in Python by:
; 1. Finding all if_header nodes
; 2. Finding their next siblings until else_header or end_if
; 3. Grouping those siblings as the body

