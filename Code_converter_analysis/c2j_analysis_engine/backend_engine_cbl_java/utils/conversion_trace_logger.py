"""
Conversion Pipeline Trace Logger
Provides detailed tracing for the entire COBOL-to-Java conversion pipeline
"""
import json
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
from contextlib import contextmanager


class ConversionTraceLogger:
    """Detailed trace logger for conversion pipeline"""
    
    def __init__(self, session_id: str, output_dir: Path):
        self.session_id = session_id
        self.output_dir = Path(output_dir)
        self.trace_dir = self.output_dir / "trace_logs"
        self.trace_dir.mkdir(parents=True, exist_ok=True)
        
        # Trace file paths
        self.main_trace_file = self.trace_dir / f"conversion_trace_{session_id}.log"
        self.timeline_file = self.trace_dir / f"timeline_{session_id}.jsonl"
        self.errors_file = self.trace_dir / f"errors_{session_id}.log"
        self.summary_file = self.trace_dir / f"summary_{session_id}.json"
        
        # Tracking data
        self.start_time = time.time()
        self.stages = []
        self.current_stage = None
        self.errors = []
        self.warnings = []
        self.files_processed = []
        self.llm_calls = []
        self.validations = []
        
        # Initialize trace file
        self._write_header()
    
    def _write_header(self):
        """Write trace file header"""
        with open(self.main_trace_file, 'w', encoding='utf-8') as f:
            f.write("=" * 120 + "\n")
            f.write(f"COBOL-TO-JAVA CONVERSION TRACE LOG\n")
            f.write(f"Session ID: {self.session_id}\n")
            f.write(f"Start Time: {datetime.now().isoformat()}\n")
            f.write(f"Output Directory: {self.output_dir}\n")
            f.write("=" * 120 + "\n\n")
    
    def _append_to_trace(self, message: str):
        """Append message to main trace file"""
        with open(self.main_trace_file, 'a', encoding='utf-8') as f:
            timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]
            f.write(f"[{timestamp}] {message}\n")
    
    def _append_to_timeline(self, event: Dict[str, Any]):
        """Append event to timeline file"""
        event['timestamp'] = datetime.now().isoformat()
        event['elapsed_ms'] = (time.time() - self.start_time) * 1000
        with open(self.timeline_file, 'a', encoding='utf-8') as f:
            f.write(json.dumps(event, default=str) + '\n')
    
    @contextmanager
    def stage(self, stage_name: str, component: str, **metadata):
        """Context manager for tracking a conversion stage"""
        stage_data = {
            'name': stage_name,
            'component': component,
            'start_time': time.time(),
            'metadata': metadata,
            'success': False,
            'errors': [],
            'warnings': []
        }
        
        self.current_stage = stage_data
        self._append_to_trace(f"\n{'=' * 100}")
        self._append_to_trace(f"🚀 STAGE START: {stage_name}")
        self._append_to_trace(f"   Component: {component}")
        if metadata:
            self._append_to_trace(f"   Metadata: {json.dumps(metadata, default=str)}")
        self._append_to_trace(f"{'=' * 100}")
        
        self._append_to_timeline({
            'event_type': 'STAGE_START',
            'stage': stage_name,
            'component': component,
            'metadata': metadata
        })
        
        try:
            yield stage_data
            stage_data['success'] = True
            duration_ms = (time.time() - stage_data['start_time']) * 1000
            stage_data['duration_ms'] = duration_ms
            
            self._append_to_trace(f"✅ STAGE COMPLETE: {stage_name} ({duration_ms:.2f}ms)")
            self._append_to_timeline({
                'event_type': 'STAGE_END',
                'stage': stage_name,
                'component': component,
                'duration_ms': duration_ms,
                'success': True
            })
            
        except Exception as e:
            stage_data['success'] = False
            stage_data['error'] = str(e)
            duration_ms = (time.time() - stage_data['start_time']) * 1000
            stage_data['duration_ms'] = duration_ms
            
            self._append_to_trace(f"❌ STAGE FAILED: {stage_name} ({duration_ms:.2f}ms)")
            self._append_to_trace(f"   Error: {str(e)}")
            self._append_to_timeline({
                'event_type': 'STAGE_FAILED',
                'stage': stage_name,
                'component': component,
                'duration_ms': duration_ms,
                'error': str(e)
            })
            
            self.log_error(stage_name, str(e), component=component)
            raise
        finally:
            self.stages.append(stage_data)
            self.current_stage = None
    
    def log_file_operation(self, operation: str, file_path: str, status: str = "success", **metadata):
        """Log file operation"""
        file_data = {
            'operation': operation,
            'file_path': str(file_path),
            'status': status,
            'timestamp': datetime.now().isoformat(),
            'metadata': metadata
        }
        self.files_processed.append(file_data)
        
        icon = "📁" if status == "success" else "⚠️"
        self._append_to_trace(f"{icon} FILE {operation.upper()}: {file_path} [{status}]")
        if metadata:
            self._append_to_trace(f"   Details: {json.dumps(metadata, default=str)}")
        
        self._append_to_timeline({
            'event_type': 'FILE_OPERATION',
            'operation': operation,
            'file_path': str(file_path),
            'status': status,
            'metadata': metadata
        })
    
    def log_llm_call(self, model: str, purpose: str, prompt_tokens: Optional[int] = None,
                     completion_tokens: Optional[int] = None, duration_ms: Optional[float] = None,
                     **metadata):
        """Log LLM API call"""
        llm_data = {
            'model': model,
            'purpose': purpose,
            'prompt_tokens': prompt_tokens,
            'completion_tokens': completion_tokens,
            'duration_ms': duration_ms,
            'timestamp': datetime.now().isoformat(),
            'metadata': metadata
        }
        self.llm_calls.append(llm_data)
        
        self._append_to_trace(f"🤖 LLM CALL: {model} for {purpose}")
        if prompt_tokens and completion_tokens:
            self._append_to_trace(f"   Tokens: {prompt_tokens} prompt + {completion_tokens} completion = {prompt_tokens + completion_tokens} total")
        if duration_ms:
            self._append_to_trace(f"   Duration: {duration_ms:.2f}ms")
        
        self._append_to_timeline({
            'event_type': 'LLM_CALL',
            'model': model,
            'purpose': purpose,
            'prompt_tokens': prompt_tokens,
            'completion_tokens': completion_tokens,
            'duration_ms': duration_ms,
            'metadata': metadata
        })
    
    def log_validation(self, validator: str, passed: bool, file_path: Optional[str] = None,
                      issues: Optional[List[str]] = None, **metadata):
        """Log validation result"""
        validation_data = {
            'validator': validator,
            'passed': passed,
            'file_path': str(file_path) if file_path else None,
            'issues': issues or [],
            'timestamp': datetime.now().isoformat(),
            'metadata': metadata
        }
        self.validations.append(validation_data)
        
        icon = "✅" if passed else "❌"
        self._append_to_trace(f"{icon} VALIDATION: {validator} - {'PASSED' if passed else 'FAILED'}")
        if file_path:
            self._append_to_trace(f"   File: {file_path}")
        if issues:
            self._append_to_trace(f"   Issues ({len(issues)}):")
            for issue in issues[:5]:  # Show first 5 issues
                self._append_to_trace(f"     - {issue}")
            if len(issues) > 5:
                self._append_to_trace(f"     ... and {len(issues) - 5} more")
        
        self._append_to_timeline({
            'event_type': 'VALIDATION',
            'validator': validator,
            'passed': passed,
            'file_path': str(file_path) if file_path else None,
            'issues_count': len(issues) if issues else 0,
            'metadata': metadata
        })
    
    def log_error(self, context: str, error_message: str, **metadata):
        """Log error"""
        error_data = {
            'context': context,
            'message': error_message,
            'timestamp': datetime.now().isoformat(),
            'metadata': metadata
        }
        self.errors.append(error_data)
        
        self._append_to_trace(f"❌ ERROR in {context}: {error_message}")
        if metadata:
            self._append_to_trace(f"   Context: {json.dumps(metadata, default=str)}")
        
        # Also write to errors file
        with open(self.errors_file, 'a', encoding='utf-8') as f:
            f.write(f"\n{'=' * 80}\n")
            f.write(f"[{datetime.now().isoformat()}] ERROR in {context}\n")
            f.write(f"Message: {error_message}\n")
            if metadata:
                f.write(f"Context: {json.dumps(metadata, default=str, indent=2)}\n")
            f.write(f"{'=' * 80}\n")
        
        self._append_to_timeline({
            'event_type': 'ERROR',
            'context': context,
            'message': error_message,
            'metadata': metadata
        })
    
    def log_warning(self, context: str, warning_message: str, **metadata):
        """Log warning"""
        warning_data = {
            'context': context,
            'message': warning_message,
            'timestamp': datetime.now().isoformat(),
            'metadata': metadata
        }
        self.warnings.append(warning_data)
        
        self._append_to_trace(f"⚠️  WARNING in {context}: {warning_message}")
        if metadata:
            self._append_to_trace(f"   Context: {json.dumps(metadata, default=str)}")
        
        self._append_to_timeline({
            'event_type': 'WARNING',
            'context': context,
            'message': warning_message,
            'metadata': metadata
        })
    
    def log_info(self, message: str, **metadata):
        """Log info message"""
        self._append_to_trace(f"ℹ️  {message}")
        if metadata:
            self._append_to_trace(f"   {json.dumps(metadata, default=str)}")
        
        self._append_to_timeline({
            'event_type': 'INFO',
            'message': message,
            'metadata': metadata
        })
    
    def finalize(self):
        """Finalize trace and write summary"""
        total_duration_ms = (time.time() - self.start_time) * 1000
        
        # Write summary
        summary = {
            'session_id': self.session_id,
            'start_time': datetime.fromtimestamp(self.start_time).isoformat(),
            'end_time': datetime.now().isoformat(),
            'total_duration_ms': total_duration_ms,
            'stages': [
                {
                    'name': s['name'],
                    'component': s['component'],
                    'success': s['success'],
                    'duration_ms': s.get('duration_ms', 0)
                }
                for s in self.stages
            ],
            'statistics': {
                'total_stages': len(self.stages),
                'successful_stages': sum(1 for s in self.stages if s['success']),
                'failed_stages': sum(1 for s in self.stages if not s['success']),
                'files_processed': len(self.files_processed),
                'llm_calls': len(self.llm_calls),
                'total_llm_tokens': sum(
                    (c.get('prompt_tokens', 0) + c.get('completion_tokens', 0))
                    for c in self.llm_calls
                ),
                'validations': len(self.validations),
                'validations_passed': sum(1 for v in self.validations if v['passed']),
                'validations_failed': sum(1 for v in self.validations if not v['passed']),
                'errors': len(self.errors),
                'warnings': len(self.warnings)
            },
            'errors': self.errors,
            'warnings': self.warnings
        }
        
        with open(self.summary_file, 'w', encoding='utf-8') as f:
            json.dump(summary, f, indent=2, default=str)
        
        # Write footer to trace file
        self._append_to_trace(f"\n{'=' * 120}")
        self._append_to_trace(f"CONVERSION TRACE COMPLETE")
        self._append_to_trace(f"Total Duration: {total_duration_ms:.2f}ms ({total_duration_ms/1000:.2f}s)")
        self._append_to_trace(f"Stages: {len(self.stages)} ({summary['statistics']['successful_stages']} successful, {summary['statistics']['failed_stages']} failed)")
        self._append_to_trace(f"Files Processed: {len(self.files_processed)}")
        self._append_to_trace(f"LLM Calls: {len(self.llm_calls)} (Total tokens: {summary['statistics']['total_llm_tokens']})")
        self._append_to_trace(f"Validations: {len(self.validations)} ({summary['statistics']['validations_passed']} passed, {summary['statistics']['validations_failed']} failed)")
        self._append_to_trace(f"Errors: {len(self.errors)}")
        self._append_to_trace(f"Warnings: {len(self.warnings)}")
        self._append_to_trace(f"Summary saved to: {self.summary_file}")
        self._append_to_trace(f"{'=' * 120}\n")
        
        return summary
