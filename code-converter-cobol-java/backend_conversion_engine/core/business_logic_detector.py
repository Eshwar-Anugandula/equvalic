"""
Business Logic Detector
Identifies critical business logic patterns in IR that must be preserved in Java conversion.

This module detects:
- EVALUATE statements (conditional business rules)
- COMPUTE statements (business calculations)
- Nested IF statements (complex logic)
- Conditional MOVE statements (state changes)
"""

import logging
from typing import Dict, List, Any, Optional

logger = logging.getLogger(__name__)


class BusinessLogicDetector:
    """Detects business logic patterns in IR"""
    
    def __init__(self):
        self.patterns = {
            'evaluate_statements': [],
            'compute_statements': [],
            'conditional_moves': [],
            'nested_ifs': [],
            'perform_statements': [],
            'add_statements': [],
            'complexity_score': 0
        }
    
    def detect_business_logic(self, ir_data: dict) -> dict:
        """
        Detect all business logic patterns in IR
        
        Args:
            ir_data: Complete IR data structure
        
        Returns:
            {
                'evaluate_statements': [...],
                'compute_statements': [...],
                'conditional_moves': [...],
                'nested_ifs': [...],
                'complexity_score': int,
                'has_critical_logic': bool
            }
        """
        self.patterns = {
            'evaluate_statements': [],
            'compute_statements': [],
            'conditional_moves': [],
            'nested_ifs': [],
            'perform_statements': [],
            'add_statements': [],
            'complexity_score': 0
        }
        
        # Traverse IR and detect patterns
        self._traverse_and_detect(ir_data, depth=0)
        
        # Determine if critical logic exists
        self.patterns['has_critical_logic'] = (
            len(self.patterns['evaluate_statements']) > 0 or
            len(self.patterns['compute_statements']) > 3 or
            len(self.patterns['nested_ifs']) > 2 or
            len(self.patterns['perform_statements']) > 0
        )
        
        logger.info(f"Business logic detection complete: "
                   f"EVALUATE={len(self.patterns['evaluate_statements'])}, "
                   f"COMPUTE={len(self.patterns['compute_statements'])}, "
                   f"Nested IFs={len(self.patterns['nested_ifs'])}, "
                   f"Complexity={self.patterns['complexity_score']}")
        
        return self.patterns.copy()
    
    def detect_in_paragraph(self, paragraph_data: dict) -> dict:
        """
        Detect business logic in a specific paragraph
        
        Args:
            paragraph_data: Paragraph data with statements
        
        Returns:
            Business logic patterns found in this paragraph
        """
        self.patterns = {
            'evaluate_statements': [],
            'compute_statements': [],
            'conditional_moves': [],
            'nested_ifs': [],
            'perform_statements': [],
            'add_statements': [],
            'complexity_score': 0
        }
        
        statements = paragraph_data.get('statements', [])
        self._traverse_and_detect(statements, depth=0)
        
        self.patterns['has_critical_logic'] = (
            len(self.patterns['evaluate_statements']) > 0 or
            len(self.patterns['compute_statements']) > 2 or
            len(self.patterns['perform_statements']) > 0
        )
        
        return self.patterns.copy()
    
    def _traverse_and_detect(self, obj: Any, depth: int = 0):
        """Recursively traverse IR and detect patterns"""
        if isinstance(obj, dict):
            stype = obj.get('stype')
            
            # Detect EVALUATE (CRITICAL!)
            if stype == 'EVALUATE':
                data = obj.get('data', {})
                when_clauses = data.get('when_clauses', [])
                
                self.patterns['evaluate_statements'].append({
                    'location': self._get_location(obj),
                    'subject': data.get('subject', 'TRUE'),
                    'branches': len(when_clauses),
                    'depth': depth,
                    'has_other': any(c.get('is_other', False) for c in when_clauses),
                    'conditions': [c.get('condition', 'OTHER') for c in when_clauses],
                    'data': obj
                })
                
                # High complexity for EVALUATE
                self.patterns['complexity_score'] += 5 * len(when_clauses)
                
                logger.debug(f"Detected EVALUATE at {self._get_location(obj)}: "
                           f"{len(when_clauses)} branches")
            
            # Detect COMPUTE (business calculations)
            elif stype == 'COMPUTE':
                data = obj.get('data', {})
                expression = data.get('expression', '')
                target = data.get('target', '')
                
                self.patterns['compute_statements'].append({
                    'location': self._get_location(obj),
                    'target': target,
                    'expression': expression,
                    'data': obj
                })
                
                # Medium complexity for COMPUTE
                self.patterns['complexity_score'] += 2
                
                logger.debug(f"Detected COMPUTE at {self._get_location(obj)}: "
                           f"{target} = {expression}")
            
            # Detect nested IFs
            elif stype == 'IF':
                data = obj.get('data', {})
                condition = data.get('condition', '')
                
                if depth > 0:  # Only count nested IFs
                    self.patterns['nested_ifs'].append({
                        'location': self._get_location(obj),
                        'condition': condition,
                        'depth': depth,
                        'data': obj
                    })
                    
                    # Complexity increases with nesting depth
                    self.patterns['complexity_score'] += 3 * depth
                    
                    logger.debug(f"Detected nested IF at {self._get_location(obj)}: "
                               f"depth={depth}, condition={condition}")
            
            # Detect conditional MOVE (state changes)
            elif stype == 'MOVE' and depth > 0:
                data = obj.get('data', {})
                source = data.get('source', '')
                targets = data.get('targets', [])
                
                self.patterns['conditional_moves'].append({
                    'location': self._get_location(obj),
                    'source': source,
                    'targets': targets,
                    'depth': depth,
                    'data': obj
                })
                
                # Low complexity for conditional MOVE
                self.patterns['complexity_score'] += 1

            # Detect PERFORM targets (control-flow sequencing)
            elif stype == 'PERFORM':
                data = obj.get('data', {})
                target = data.get('target')
                if target:
                    self.patterns['perform_statements'].append({
                        'location': self._get_location(obj),
                        'target': target,
                        'data': obj
                    })

            # Detect ADD statements (counter/accumulator updates)
            elif stype == 'ADD':
                data = obj.get('data', {})
                targets = data.get('targets', [])
                self.patterns['add_statements'].append({
                    'location': self._get_location(obj),
                    'targets': targets,
                    'data': obj
                })
            
            # Recurse into nested structures
            for value in obj.values():
                self._traverse_and_detect(value, depth + 1)
        
        elif isinstance(obj, list):
            for item in obj:
                self._traverse_and_detect(item, depth)
    
    def _get_location(self, obj: dict) -> str:
        """Get location info from IR node"""
        data = obj.get('data', {})
        line = data.get('line', 'unknown')
        return f"line {line}"
    
    def generate_report(self, patterns: dict) -> str:
        """Generate human-readable report"""
        report = []
        report.append("=" * 70)
        report.append("BUSINESS LOGIC ANALYSIS REPORT")
        report.append("=" * 70)
        report.append("")
        
        # Summary
        report.append(f"Complexity Score: {patterns['complexity_score']}")
        report.append(f"Critical Logic: {'YES' if patterns['has_critical_logic'] else 'NO'}")
        report.append("")
        
        # EVALUATE statements (CRITICAL!)
        if patterns['evaluate_statements']:
            report.append(f"⚠️  EVALUATE Statements: {len(patterns['evaluate_statements'])} (CRITICAL)")
            report.append("-" * 70)
            for i, eval_stmt in enumerate(patterns['evaluate_statements'], 1):
                report.append(f"  {i}. {eval_stmt['location']}")
                report.append(f"     Subject: {eval_stmt['subject']}")
                report.append(f"     Branches: {eval_stmt['branches']}")
                report.append(f"     Has WHEN OTHER: {eval_stmt['has_other']}")
                report.append(f"     Conditions:")
                for j, cond in enumerate(eval_stmt['conditions'][:5], 1):
                    report.append(f"       {j}. {cond}")
                if len(eval_stmt['conditions']) > 5:
                    report.append(f"       ... and {len(eval_stmt['conditions']) - 5} more")
                report.append("")
        
        # COMPUTE statements
        if patterns['compute_statements']:
            report.append(f"📊 COMPUTE Statements: {len(patterns['compute_statements'])}")
            report.append("-" * 70)
            for i, comp_stmt in enumerate(patterns['compute_statements'], 1):
                report.append(f"  {i}. {comp_stmt['location']}: "
                            f"{comp_stmt['target']} = {comp_stmt['expression']}")
            report.append("")
        
        # Nested IFs
        if patterns['nested_ifs']:
            report.append(f"🔀 Nested IF Statements: {len(patterns['nested_ifs'])}")
            report.append("-" * 70)
            for i, if_stmt in enumerate(patterns['nested_ifs'], 1):
                report.append(f"  {i}. {if_stmt['location']} (depth={if_stmt['depth']}): "
                            f"{if_stmt['condition']}")
            report.append("")
        
        # Conditional MOVEs
        if patterns['conditional_moves']:
            report.append(f"📝 Conditional MOVE Statements: {len(patterns['conditional_moves'])}")
            report.append("-" * 70)
            for i, move_stmt in enumerate(patterns['conditional_moves'][:10], 1):
                targets_str = ', '.join(move_stmt['targets'])
                report.append(f"  {i}. {move_stmt['location']}: "
                            f"MOVE {move_stmt['source']} TO {targets_str}")
            if len(patterns['conditional_moves']) > 10:
                report.append(f"  ... and {len(patterns['conditional_moves']) - 10} more")
            report.append("")
        
        report.append("=" * 70)
        
        return '\n'.join(report)
    
    def get_critical_patterns(self, patterns: dict) -> List[dict]:
        """
        Get list of critical patterns that MUST be validated
        
        Returns:
            List of critical pattern descriptions
        """
        critical = []
        
        # All EVALUATE statements are critical
        for eval_stmt in patterns.get('evaluate_statements', []):
            critical.append({
                'type': 'EVALUATE',
                'severity': 'CRITICAL',
                'location': eval_stmt['location'],
                'description': f"EVALUATE with {eval_stmt['branches']} branches",
                'validation_required': True,
                'data': eval_stmt
            })
        
        # COMPUTE statements with complex expressions
        for comp_stmt in patterns.get('compute_statements', []):
            if len(comp_stmt['expression']) > 20:  # Complex expression
                critical.append({
                    'type': 'COMPUTE',
                    'severity': 'HIGH',
                    'location': comp_stmt['location'],
                    'description': f"Complex calculation: {comp_stmt['target']}",
                    'validation_required': True,
                    'data': comp_stmt
                })
        
        # Deeply nested IFs (depth > 2)
        for if_stmt in patterns.get('nested_ifs', []):
            if if_stmt['depth'] > 2:
                critical.append({
                    'type': 'NESTED_IF',
                    'severity': 'MEDIUM',
                    'location': if_stmt['location'],
                    'description': f"Deeply nested IF (depth={if_stmt['depth']})",
                    'validation_required': True,
                    'data': if_stmt
                })
        
        return critical
