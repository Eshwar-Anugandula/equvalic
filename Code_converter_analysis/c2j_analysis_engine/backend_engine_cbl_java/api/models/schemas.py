"""
Pydantic schemas for API request/response models
"""
from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any, Literal
from datetime import datetime


class ProjectCreate(BaseModel):
    """Schema for creating a new project"""
    name: str = Field(..., description="Project name")
    description: Optional[str] = Field(None, description="Project description")


class ProjectResponse(BaseModel):
    """Schema for project response"""
    project_id: str
    name: str
    description: Optional[str]
    created_at: datetime
    status: str
    has_source_file: bool
    has_converted_code: bool
    has_refined_code: bool
    has_analysis: bool


class FileUploadResponse(BaseModel):
    """Schema for file upload response"""
    file_id: str
    filename: str
    file_size: int
    uploaded_at: datetime
    project_id: str


class ProjectFileInfo(BaseModel):
    """Schema for project file metadata"""
    file_id: str
    filename: str
    relative_path: str = Field(..., description="Path within directory structure")
    file_size: int
    uploaded_at: datetime
    is_active: bool = Field(False, description="Whether this file is currently selected for processing")


class DirectoryUploadResponse(BaseModel):
    """Schema for directory upload response"""
    files: List[ProjectFileInfo]
    total_files: int
    project_id: str
    upload_type: str = Field("directory", description="Type of upload")


class FileListResponse(BaseModel):
    """Schema for listing project files"""
    files: List[ProjectFileInfo]
    total_files: int
    active_file_id: Optional[str] = None


class ProjectFilesSummaryResponse(BaseModel):
    """Schema for project files breakdown by extension (single source of truth from backend)"""
    total: int = Field(..., description="Total number of files")
    by_extension: Dict[str, int] = Field(..., description="Count per extension, e.g. {'.cbl': 42, '.jcl': 15}")


class FileSelectResponse(BaseModel):
    """Schema for file selection response"""
    file_id: str
    filename: str
    relative_path: str
    content: str
    file_size: int
    project_id: str


class ParseRequest(BaseModel):
    """Schema for parse request"""
    format: Literal["FIXED", "VARIABLE", "FREE"] = Field("FIXED", description="COBOL source format")
    visualize_ast: bool = Field(False, description="Generate AST visualization")
    debug_structure: bool = Field(False, description="Print debug structure")


class ParseResponse(BaseModel):
    """Schema for parse response"""
    success: bool
    conversion_id: Optional[str] = Field(None, description="Unique conversion ID for traceability")
    ast_json_path: Optional[str] = None
    ast_html_path: Optional[str] = None
    processing_time: float
    message: str
    ir_conversion_success: Optional[bool] = None
    ir_json_path: Optional[str] = None
    dependency_graph_path: Optional[str] = None
    program_summary_path: Optional[str] = None
    warnings: Optional[List[str]] = None


class AnalysisRequest(BaseModel):
    """Schema for analysis request"""
    analysis_type: Literal["script", "blocks", "both"] = Field("both", description="Type of analysis")


class ScriptAnalysisResponse(BaseModel):
    """Schema for script analysis response"""
    success: bool
    statistics: Dict[str, Any]
    metadata: Dict[str, Any]
    dependencies: List[Dict[str, Any]]
    processing_time: float


class BlockAnalysisResponse(BaseModel):
    """Schema for block analysis response"""
    success: bool
    blocks: List[Dict[str, Any]]
    summaries: Dict[str, str]
    processing_time: float


class ConversionRequest(BaseModel):
    """Schema for conversion request"""
    token_threshold: Optional[int] = Field(None, description="Token threshold for decomposition")
    visualize_ast: bool = Field(False, description="Generate AST visualization")
    debug_structure: bool = Field(False, description="Print debug structure")


class GithubConvertRequest(BaseModel):
    """Schema for converting COBOL files from a GitHub repo/branch"""
    repo_url: str = Field(..., description="Public GitHub repository URL")
    branch: str = Field("main", description="Branch to clone")
    subdir: Optional[str] = Field(None, description="Optional subdirectory inside the repo to scan")
    project_name: Optional[str] = Field(None, description="Optional project name override")


class GithubConvertResponse(BaseModel):
    """Summary response for GitHub repo conversion"""
    repo_root: str
    workdir: str
    total_cobol_files: int
    results: List[Dict[str, Any]]
    idioms_path: Optional[str] = Field(None, description="Path to idioms mapping file")


class ConversionResponse(BaseModel):
    """Schema for conversion response"""
    success: bool
    conversion_id: str = Field(..., description="Unique conversion ID for traceability")
    project_id: str
    output_path: Optional[str] = None
    processing_time: float
    message: str
    status: str = "completed"
    metadata: Optional[Dict[str, Any]] = Field(None, description="Additional metadata including maven_validation results")


class ConversionStatusResponse(BaseModel):
    """Schema for conversion status response"""
    task_id: str
    conversion_id: Optional[str] = Field(None, description="Unique conversion ID for traceability")
    status: Literal["pending", "running", "completed", "failed", "cancelled"]
    progress: float = Field(0.0, ge=0.0, le=100.0)
    current_step: Optional[str] = None
    error: Optional[str] = None
    processing_time: Optional[float] = None
    output_path: Optional[str] = None


class IssuesAnalysisRequest(BaseModel):
    """Schema for issues analysis request"""
    analyze_converted: bool = Field(True, description="Analyze converted code")
    analyze_refined: bool = Field(False, description="Analyze refined code")


class IssuesAnalysisResponse(BaseModel):
    """Schema for issues analysis response"""
    success: bool
    issues_found: int
    error_count: int
    warning_count: int
    info_count: int
    issues: List[Dict[str, Any]]
    summary: Dict[str, Any]
    processing_time: float


class RefinementRequest(BaseModel):
    """Schema for refinement request"""
    max_iterations: int = Field(3, ge=1, le=10, description="Maximum refinement iterations")
    analyze_issues_first: bool = Field(True, description="Analyze issues before refinement")


class RefinementResponse(BaseModel):
    """Schema for refinement response"""
    success: bool
    conversion_id: Optional[str] = Field(None, description="Unique conversion ID for traceability")
    iterations_completed: int
    issues_fixed: int
    refined_code_path: Optional[str] = None
    summary: Dict[str, Any]
    processing_time: float


class LintingRequest(BaseModel):
    """Schema for linting request"""
    fix_issues: bool = Field(True, description="Apply auto-fixes")
    format_code: bool = Field(True, description="Format code")


class LintingResponse(BaseModel):
    """Schema for linting response"""
    success: bool
    issues_found: int
    issues_fixed: int
    lint_report_path: Optional[str] = None
    processing_time: float


class TestGenerationRequest(BaseModel):
    """Schema for test generation request"""
    chunk_code: bool = Field(True, description="Chunk code for large scripts")
    test_framework: Literal["pytest", "unittest"] = Field("pytest", description="Test framework")


class TestGenerationResponse(BaseModel):
    """Schema for test generation response"""
    success: bool
    test_notebook_path: Optional[str] = None
    test_count: int = 0
    processing_time: float


class PipelineRequest(BaseModel):
    """Schema for full pipeline request"""
    analyze_issues: bool = Field(True, description="Run issues analysis")
    refine_code: bool = Field(True, description="Run code refinement")
    lint_code: bool = Field(True, description="Run linting")
    generate_tests: bool = Field(True, description="Generate unit tests")
    max_refinement_iterations: int = Field(3, ge=1, le=10)
    token_threshold: Optional[int] = None


class PipelineResponse(BaseModel):
    """Schema for pipeline response"""
    success: bool
    conversion_id: str = Field(..., description="Unique conversion ID for traceability")
    project_id: str
    task_id: str
    status: str
    message: str


class PipelineStatusResponse(BaseModel):
    """Schema for pipeline status response"""
    status: Literal["pending", "running", "completed", "failed"]
    progress: float = Field(0.0, ge=0.0, le=100.0)
    current_step: Optional[str] = None
    completed_steps: List[str] = []
    results: Dict[str, Any] = {}
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


class ErrorResponse(BaseModel):
    """Schema for error response"""
    error: str
    detail: Optional[str] = None
    timestamp: datetime = Field(default_factory=datetime.now)


class LLMErrorResponse(BaseModel):
    """Schema for LLM error response"""
    success: bool = False
    error: Dict[str, Any]
    timestamp: datetime = Field(default_factory=datetime.now)


class ValidationResponse(BaseModel):
    """Schema for configuration validation response"""
    valid: bool
    issues: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []


class SyntheticDataRequest(BaseModel):
    """Schema for synthetic data generation request"""
    data_set_count: int = Field(5, ge=1, le=20, description="Number of synthetic data sets to generate")
    include_edge_cases: bool = Field(True, description="Include edge cases in synthetic data")


class SyntheticDataResponse(BaseModel):
    """Schema for synthetic data generation response"""
    success: bool
    synthetic_data: Dict[str, Any]
    data_set_count: int
    file_path: Optional[str] = None
    processing_time: float


class TestExecutionRequest(BaseModel):
    """Schema for test execution request"""
    use_synthetic_data: bool = Field(True, description="Use synthetic data for testing")
    compare_results: bool = Field(True, description="Compare COBOL and Java results")


class TestExecutionResponse(BaseModel):
    """Schema for test execution response"""
    success: bool
    comparison_results: Dict[str, Any]
    total_tests: int
    passed_tests: int
    failed_tests: int
    match_percentage: float
    processing_time: float


class CodeSummaryRequest(BaseModel):
    """Schema for code summary generation request"""
    pass


class CodeSummaryResponse(BaseModel):
    """Schema for code summary response"""
    success: bool
    purpose: str
    key_components: List[str]
    complexity: str
    line_count: int
    function_count: int
    processing_time: float


class OptimizationRequest(BaseModel):
    """Schema for code optimization request"""
    pass


class OptimizationResponse(BaseModel):
    """Schema for code optimization response"""
    success: bool
    optimized_code: str
    bugs_fixed: int
    performance_improvement: float
    quality_score: str
    issues_resolved: int
    issues: List[Dict[str, Any]]
    processing_time: float


class ChatRequest(BaseModel):
    """Schema for chat-based code modification request"""
    message: str = Field(..., description="User's chat message requesting code changes")
    code_context: Optional[Dict[str, Any]] = Field(None, description="Selected code context (lines, code, lineRange)")


class ChatResponse(BaseModel):
    """Schema for chat-based code modification response"""
    success: bool
    response: str = Field(..., description="AI's explanation of changes")
    updated_code: Optional[str] = Field(None, description="Updated Java code if changes were made")
    code_changed: bool = Field(False, description="Whether the code was actually modified")
    processing_time: float
    message: Optional[str] = Field(None, description="Additional message (for backward compatibility)")


# Batch Conversion Schemas

class BatchConversionRequest(BaseModel):
    """Schema for batch conversion request"""
    parallel_processing: bool = Field(True, description="Enable parallel processing")
    max_workers: int = Field(8, ge=1, le=16, description="Number of parallel workers (auto-capped to min(N, 8))")


class MavenBuildResult(BaseModel):
    """Schema for Maven build results"""
    success: bool
    clean_status: str = Field(..., description="Status of mvn clean (success/failed/not_run)")
    compile_status: str = Field(..., description="Status of mvn compile (success/failed/not_run)")
    clean_output: Optional[str] = Field(default="", description="Output from mvn clean")
    compile_output: Optional[str] = Field(default="", description="Output from mvn compile")
    error: Optional[str] = Field(default=None, description="Error message if build failed")


class BatchConversionResponse(BaseModel):
    """Schema for batch conversion response"""
    success: bool
    project_name: str
    files_processed: int = Field(..., description="Number of files processed")
    modules_generated: int = Field(..., description="Number of Maven modules generated")
    output_path: str = Field(..., description="Path to generated multi-module project")
    conversion_order: List[str] = Field(..., description="Order in which files were converted")
    processing_time: float = Field(..., description="Total processing time in seconds")
    maven_build: Optional[MavenBuildResult] = Field(default=None, description="Maven build results")
    errors: Optional[List[str]] = Field(default=[], description="List of errors encountered")
    warnings: Optional[List[str]] = Field(default=[], description="List of warnings")


# Wave Plan Schemas

class ProgramStatusUpdate(BaseModel):
    """Schema for updating a program's conversion status."""
    status: str  # NOT_STARTED | IN_FLIGHT | CONVERTED | BLOCKED | DEFERRED
    blocked_reason: Optional[str] = None  # Required when status == BLOCKED


class ProgramWaveMove(BaseModel):
    """Schema for moving a program to a different wave."""
    target_wave_id: str  # e.g. "wave_3"


class WaveConversionRequest(BaseModel):
    """Schema for triggering conversion of a specific wave."""
    wave_id: str  # e.g. "wave_1"
    max_workers: Optional[int] = None
    dry_run: bool = False
    output_dir: Optional[str] = None


class ConvertAllWavesRequest(BaseModel):
    """Schema for triggering conversion of all waves."""
    max_workers: Optional[int] = None
    stop_on_wave_failure: Optional[bool] = None
    output_dir: Optional[str] = None
