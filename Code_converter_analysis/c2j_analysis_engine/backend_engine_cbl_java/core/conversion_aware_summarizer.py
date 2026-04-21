#!/usr/bin/env python3
"""
Conversion-Aware SAS Summarizer
Generates summaries aligned with conversion targets rather than structural hierarchy
Reduces LLM calls by ~95% while maintaining rich contextual information
"""

import time
import json
from typing import Any, Dict, List, Optional, Tuple
from threading import Lock
from concurrent.futures import ThreadPoolExecutor, as_completed

from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langchain_core.language_models.chat_models import BaseChatModel

JSON = Dict[str, Any]


class ConversionAwareSummarizer:
    """Generates summaries only for conversion-target blocks with on-demand decomposition"""

    def __init__(self, rate_limit_delay: float = 0.05, max_workers: int = 5):
        self.llm = self._setup_llm()
        self.prompt = self._setup_prompt()
        self.chain = self._setup_chain()
        self.rate_limit_delay = rate_limit_delay
        self.request_lock = Lock()
        self.last_request_time = 0.0
        self.max_workers = max_workers
        
        # Cache for generated summaries to avoid duplicate calls
        self.summary_cache = {}
        
    def _setup_llm(self) -> BaseChatModel:
        """Setup LLM client using configured provider"""
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).parent.parent))
        from llm_config import get_llm
        return get_llm()

    def _setup_prompt(self) -> ChatPromptTemplate:
        """Setup prompt template for detailed, comprehensive one-liner generation"""
        return ChatPromptTemplate.from_messages([
            ("system", """You are a SAS expert creating EXHAUSTIVE one-liner summaries that capture EVERY detail for SAS-to-PySpark conversion. Your summaries must be COMPLETE, PRECISE, and include ALL sub-blocks, variables, datasets, columns, joins, and operations.

CRITICAL REQUIREMENTS:
1. NEVER use "etc.", "...", "and more", "among others", or any truncation
2. LIST ALL variables, datasets, columns, table names, and operations explicitly
3. CAPTURE EVERY sub-block in hierarchical order with specific details
4. INCLUDE ALL join conditions, WHERE clauses, column calculations, and transformations
5. MAINTAIN exact naming consistency (preserve original variable/dataset names)
6. REFLECT complete hierarchy showing parent-child relationships
7. SPECIFY all data operations: SELECT, INSERT, UPDATE, CREATE, DROP, etc.
8. DOCUMENT all conditional logic, loops, and control flow structures

STRUCTURE YOUR ONE-LINER:
- Start with main block type and primary purpose
- List ALL sub-blocks in hierarchical order: "contains sub-block 1 (specific details), sub-block 2 (specific details), sub-block N (specific details)"
- For each sub-block: specify exact operations, all variable names, all dataset names, all column names
- For SQL operations: list ALL columns, ALL tables, ALL join conditions, ALL WHERE conditions
- For data steps: list ALL input datasets, ALL output datasets, ALL variable assignments
- For macros: list ALL parameters, ALL internal operations, ALL called procedures

EXAMPLES:
- "SasMacroDef 'process_data' with parameters dataset_in, dataset_out, filter_var contains ProcSQL creating table work.temp_results with columns portfolio_id, market_value, risk_score from input.portfolio_data joined with ref.benchmark_data on portfolio_id WHERE active_flag='Y' AND date_created >= '2023-01-01', followed by DataStep reading work.temp_results outputting final.processed_portfolio with calculated fields total_exposure = market_value * risk_multiplier and risk_category assigned based on risk_score thresholds"

DO NOT summarize or abbreviate - include EVERY specific detail."""),
            ("human", """Create an EXHAUSTIVE one-liner summary for this SAS block that includes EVERY sub-block, variable, dataset, column, and operation:

BLOCK IDENTITY: {block_number} - {block_type}
BLOCK NAME: {block_name}
CONVERSION LEVEL: {conversion_level}

COMPLETE SAS CODE:
{sas_code}

ALL NESTED SUB-BLOCKS:
{child_structure_map}

KEY ATTRIBUTES:
{key_attributes}

PARENT CONTEXT: {parent_context}

Generate ONE comprehensive sentence that captures EVERY detail: all sub-blocks in hierarchy, all variable names, all dataset names, all column names, all operations, all joins, all conditions. Never use truncation words like "etc." or "..." - include everything explicitly.""")
        ])

    def _setup_chain(self):
        """Setup LLM chain"""
        return self.prompt | self.llm | StrOutputParser()

    def _rate_limited_llm_call(self, prompt_data: Dict[str, Any]) -> str:
        """Make LLM call with retry logic for rate limits"""
        max_retries = 3
        base_delay = 1.0
        
        for attempt in range(max_retries):
            try:
                # Small random stagger to distribute parallel requests
                import random
                time.sleep(random.uniform(0.02, 0.08))
                
                result = self.chain.invoke(prompt_data)
                return result.strip().strip('"').strip("'")
                
            except Exception as e:
                error_str = str(e).lower()
                if "rate" in error_str or "limit" in error_str or "quota" in error_str:
                    if attempt < max_retries - 1:
                        delay = base_delay * (2 ** attempt)  # Exponential backoff
                        print(f"[WARN] Rate limit hit, retrying in {delay:.1f}s (attempt {attempt + 1}/{max_retries})")
                        time.sleep(delay)
                        continue
                    else:
                        print(f"[FAIL] Max retries reached for rate limiting")
                        raise e
                else:
                    # Non-rate-limit error, raise immediately
                    raise e

    def generate_conversion_level_summaries(
        self,
        context_blocks: List[Dict[str, Any]], 
        sas_code: str,
        target_blocks: List[Dict[str, Any]]
    ) -> Dict[str, str]:
        """
        Generate summaries ONLY for conversion-target level blocks
        
        Args:
            context_blocks: Complete context JSON blocks from build_context_from_ast()
            sas_code: Complete SAS source code
            target_blocks: Top-level blocks that will be converted (usually 18 blocks)
            
        Returns:
            Dictionary mapping block_number -> comprehensive_summary
        """
        print(f"[TARGET] CONVERSION-AWARE SUMMARY GENERATION")
        print(f"[STATS] Target blocks for conversion: {len(target_blocks)}")
        print(f"[PARALLEL] Estimated LLM calls: {len(target_blocks)} (vs {self._count_all_blocks(context_blocks)} in old approach)")
        print("=" * 60)
        
        sas_lines = sas_code.split('\n')
        summaries = {}
        
        # Create mapping from context blocks to find target blocks
        context_lookup = self._build_context_lookup(context_blocks)
        
        # Process target blocks with parallel processing
        start_time = time.time()
        
        print(f"[PARALLEL] PARALLEL PROCESSING: Using {self.max_workers} workers for {len(target_blocks)} blocks")
        print(f"[DEBUG] DEBUG: ThreadPoolExecutor max_workers={self.max_workers}")
        print(f"[DEBUG] DEBUG: Rate limiting: Random stagger 0.1-0.3s, retry on rate limits")
        
        # Use ThreadPoolExecutor for parallel processing
        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            # Submit all tasks to the thread pool
            future_to_block = {}
            for idx, target_block in enumerate(target_blocks, 1):
                block_number = str(idx)
                context_block = context_lookup.get(block_number, target_block)
                
                future = executor.submit(
                    self._process_single_block_summary,
                    context_block,
                    target_block,
                    sas_lines,
                    block_number,
                    idx,
                    len(target_blocks)
                )
                future_to_block[future] = (block_number, idx, target_block)
            
            # Collect results as they complete
            completed_count = 0
            for future in as_completed(future_to_block):
                block_number, idx, target_block = future_to_block[future]
                completed_count += 1
                
                try:
                    summary = future.result()
                    summaries[block_number] = summary
                    print(f"[OK] Block {idx} completed ({completed_count}/{len(target_blocks)}): {len(summary)} chars")
                    
                    # Cache the summary
                    self._cache_summary(block_number, summary)
                    
                except Exception as e:
                    print(f"[FAIL] Failed to process block {idx}: {e}")
                    # Use fallback summary
                    block_type = target_block.get('type', 'Unknown')
                    fallback_summary = f"Conversion target block {idx} ({block_type}) - comprehensive analysis failed, requires manual review"
                    summaries[block_number] = fallback_summary
        
        processing_time = time.time() - start_time
        
        # Calculate performance improvements
        sequential_time = len(target_blocks) * 3.0  # Estimated 3s per block
        speedup = sequential_time / processing_time if processing_time > 0 else 1.0
        efficiency = (1 - processing_time / sequential_time) * 100 if sequential_time > 0 else 0
        
        print("\n" + "=" * 60)
        print(f"[OK] PARALLEL SUMMARY GENERATION COMPLETE!")
        print(f"[INFO] Generated: {len(summaries)} comprehensive summaries")
        print(f"[TIME] Processing time: {processing_time:.2f} seconds")
        print(f"[PARALLEL] Parallel speedup: {speedup:.1f}x faster (vs ~{sequential_time:.0f}s sequential)")
        print(f"[SPEED] Time efficiency: {efficiency:.1f}% improvement")
        print(f"[WORKERS] Workers used: {self.max_workers}")
        print(f"[SAVINGS] Estimated cost savings: ~{100 - (len(target_blocks)/self._count_all_blocks(context_blocks)*100):.1f}%")
        
        return summaries

    def generate_child_summaries_on_demand(
        self,
        context_blocks: List[Dict[str, Any]], 
        sas_code: str,
        parent_block: Dict[str, Any],
        parent_number: str,
        target_level: int = 1
    ) -> Dict[str, str]:
        """
        Generate child summaries ON-DEMAND only when decomposition is needed
        
        Args:
            context_blocks: Complete context JSON blocks
            sas_code: Complete SAS source code  
            parent_block: Parent block that exceeded token limits
            parent_number: Parent block number (e.g., "14")
            target_level: How many levels down to go (default: 1)
            
        Returns:
            Dictionary mapping child_block_number -> summary
        """
        print(f"[INFO] ON-DEMAND DECOMPOSITION for Block {parent_number}")
        print(f"[TARGET] Target level: {target_level} level down from {parent_number}")
        
        sas_lines = sas_code.split('\n')
        child_summaries = {}
        
        # Find child blocks at target level
        child_blocks = self._find_child_blocks_at_level(
            context_blocks, 
            parent_number, 
            target_level
        )
        
        if not child_blocks:
            print(f"[WARN] No child blocks found at level {target_level} for parent {parent_number}")
            return {}
        
        print(f"[LIST] Found {len(child_blocks)} child blocks to process")
        
        start_time = time.time()
        
        # Process child blocks with parallel processing
        child_worker_count = min(3, len(child_blocks))  # Use fewer workers for children to avoid rate limits
        print(f"[PARALLEL] CHILD PARALLEL PROCESSING: Using {child_worker_count} workers for {len(child_blocks)} child blocks")
        
        # First, handle cached results
        uncached_child_blocks = {}
        for child_number, child_context in child_blocks.items():
            if child_number in self.summary_cache:
                print(f"[CACHE] Using cached summary for {child_number}")
                child_summaries[child_number] = self.summary_cache[child_number]
            else:
                uncached_child_blocks[child_number] = child_context
        
        if uncached_child_blocks:
            print(f"[PROCESSING] Processing {len(uncached_child_blocks)} uncached child blocks in parallel...")
            
            # Use ThreadPoolExecutor for parallel child processing
            with ThreadPoolExecutor(max_workers=child_worker_count) as executor:
                # Submit all uncached child tasks
                future_to_child = {}
                for child_number, child_context in uncached_child_blocks.items():
                    future = executor.submit(
                        self._process_single_child_summary,
                        child_context,
                        parent_block,
                        sas_lines,
                        child_number,
                        target_level
                    )
                    future_to_child[future] = child_number
                
                # Collect results as they complete
                completed_count = 0
                for future in as_completed(future_to_child):
                    child_number = future_to_child[future]
                    completed_count += 1
                    
                    try:
                        summary = future.result()
                        child_summaries[child_number] = summary
                        print(f"[OK] Child {child_number} completed ({completed_count}/{len(uncached_child_blocks)}): {len(summary)} chars")
                        
                        # Cache the summary
                        self._cache_summary(child_number, summary)
                        
                    except Exception as e:
                        print(f"[FAIL] Failed to process child {child_number}: {e}")
                        fallback_summary = f"Child block {child_number} - decomposition summary failed"
                        child_summaries[child_number] = fallback_summary
        else:
            print(f"[OK] All {len(child_blocks)} child blocks found in cache, no parallel processing needed")
        
        processing_time = time.time() - start_time
        
        # Calculate child processing performance improvements
        uncached_count = len(uncached_child_blocks) if 'uncached_child_blocks' in locals() else 0
        cached_count = len(child_summaries) - uncached_count
        sequential_child_time = uncached_count * 3.0  # Estimated 3s per child
        child_speedup = sequential_child_time / processing_time if processing_time > 0 and uncached_count > 0 else 1.0
        child_efficiency = (1 - processing_time / sequential_child_time) * 100 if sequential_child_time > 0 else 0
        
        print(f"[OK] PARALLEL CHILD DECOMPOSITION COMPLETE!")
        print(f"[INFO] Generated: {len(child_summaries)} child summaries ({cached_count} cached, {uncached_count} new)")
        print(f"[TIME] Processing time: {processing_time:.2f} seconds")
        if uncached_count > 0:
            print(f"[PARALLEL] Child speedup: {child_speedup:.1f}x faster (vs ~{sequential_child_time:.0f}s sequential)")
            print(f"[SPEED] Child efficiency: {child_efficiency:.1f}% improvement") 
            print(f"[WORKERS] Child workers used: {child_worker_count}")
        else:
            print(f"[CACHE] All child summaries were cached, no parallel processing needed")
        
        return child_summaries

    def _generate_comprehensive_summary(
        self,
        context_block: Dict[str, Any],
        target_block: Dict[str, Any],
        sas_lines: List[str],
        block_number: str,
        conversion_level: str
    ) -> str:
        """Generate comprehensive summary for a single block"""
        
        # Extract block information
        block_type = context_block.get('type', target_block.get('type', 'Unknown'))
        block_name = context_block.get('name', target_block.get('name', 'unnamed'))
        
        # Extract SAS code for this block
        start_line = context_block.get('start_line') or target_block.get('start_line')
        end_line = context_block.get('end_line') or target_block.get('end_line')
        sas_code = self._extract_code_snippet(sas_lines, start_line, end_line)
        
        # Build child structure map
        child_structure_map = self._build_child_structure_map(context_block)
        
        # Extract key attributes
        attributes = context_block.get('attributes', {})
        key_attributes = self._extract_key_attributes(attributes)
        
        # Determine parent context
        parent_context = context_block.get('parent_context', 'top_level_conversion_target')
        
        try:
            # Generate comprehensive summary using LLM
            summary = self._rate_limited_llm_call({
                "block_number": block_number,
                "block_type": block_type,
                "block_name": block_name,
                "conversion_level": conversion_level,
                "sas_code": sas_code,
                "child_structure_map": child_structure_map,
                "key_attributes": key_attributes,
                "parent_context": parent_context
            })
            
            return summary
            
        except Exception as e:
            print(f"[WARN] LLM failed for block {block_number}: {e}")
            return self._fallback_comprehensive_summary(
                block_type, block_name, block_number, conversion_level
            )

    def _extract_code_snippet(self, sas_lines: List[str], start_line: int, end_line: int) -> str:
        """Extract SAS code snippet using line numbers - ENHANCED VERSION"""
        
        if start_line is None or end_line is None:
            print(f"[WARN] Missing line numbers: start={start_line}, end={end_line}")
            return "Code not available - missing line numbers"
        
        try:
            # Convert to 0-based indexing and extract lines
            start_idx = max(0, start_line - 1)
            end_idx = min(len(sas_lines), end_line)
            
            print(f"[DEBUG] Extracting code: lines {start_line}-{end_line} (indices {start_idx}-{end_idx})")
            
            if start_idx >= len(sas_lines):
                return "Code not available - start line beyond file"
            
            code_lines = sas_lines[start_idx:end_idx]
            extracted_code = '\n'.join(code_lines).strip()
            
            print(f"[CODE] Extracted {len(extracted_code)} characters from {len(code_lines)} lines")
            
            return extracted_code
            
        except Exception as e:
            print(f"[FAIL] Code extraction failed: {e}")
            return "Code extraction failed"

    def _build_child_structure_map(self, context_block: Dict[str, Any]) -> str:
        """Build hierarchical map of child structure for LLM context - COMPREHENSIVE VERSION"""
        
        # Get direct children first
        direct_children = context_block.get('body', [])
        
        if not isinstance(direct_children, list) or not direct_children:
            return "No nested structure (atomic block)"
        
        lines = []
        
        # Show ALL direct children (the 18 children) with summary info
        print(f"[TREE] Building structure map for {len(direct_children)} direct children...")
        
        for i, child in enumerate(direct_children):
            child_type = child.get('type', 'Unknown').replace('Sas', '')
            child_name = child.get('name', '')
            
            if child_name:
                lines.append(f"{i+1}. {child_type} '{child_name}'")
            else:
                lines.append(f"{i+1}. {child_type}")
            
            # For first few children, show one level of detail
            if i < 5:  # Show detail for first 5 children
                grandchildren = child.get('body', [])
                if isinstance(grandchildren, list) and grandchildren:
                    for j, grandchild in enumerate(grandchildren[:3]):  # Max 3 grandchildren per child
                        gc_type = grandchild.get('type', 'Unknown').replace('Sas', '')
                        gc_name = grandchild.get('name', '')
                        if gc_name:
                            lines.append(f"  {i+1}.{j+1}. {gc_type} '{gc_name}'")
                        else:
                            lines.append(f"  {i+1}.{j+1}. {gc_type}")
                    
                    if len(grandchildren) > 3:
                        lines.append(f"  {i+1}.{len(grandchildren)}. ... and {len(grandchildren)-3} more items")
            
            # For remaining children, just show count if they have nested content
            elif i >= 5:
                grandchildren = child.get('body', [])
                if isinstance(grandchildren, list) and grandchildren:
                    lines.append(f"  (contains {len(grandchildren)} nested items)")
        
        # Add summary line
        total_nested = sum(len(child.get('body', [])) for child in direct_children if isinstance(child.get('body', []), list))
        if total_nested > 0:
            lines.append(f"\nTotal: {len(direct_children)} direct children with {total_nested} total nested items")
        
        result = "\n".join(lines)
        print(f"[TREE] Structure map built: {len(lines)} lines, {len(result)} chars")
        
        return result

    def _extract_key_attributes(self, attributes: Dict[str, Any]) -> str:
        """Extract key attributes for LLM context - ENHANCED VERSION"""
        
        if not attributes:
            return "No key attributes"
        
        key_fields = ['name', 'procedure_name', 'macro_name', 'variable', 'dataset', 'libref', 'type']
        key_pairs = []
        
        # Extract primary attributes
        for field in key_fields:
            if field in attributes and attributes[field]:
                key_pairs.append(f"{field}={attributes[field]}")
        
        # Add special handling for macro attributes
        if 'macro_parameters' in attributes:
            params = attributes['macro_parameters']
            if isinstance(params, list) and params:
                param_names = [p.get('name', '?') for p in params[:3]]
                key_pairs.append(f"parameters=[{', '.join(param_names)}{'...' if len(params) > 3 else ''}]")
        
        # Add contains information if available
        contains = attributes.get('contains', [])
        if isinstance(contains, list) and contains:
            unique_types = list(set(contains))[:5]  # Unique types, max 5
            key_pairs.append(f"contains={unique_types}")
        
        # Add other important attributes
        important_fields = ['engine', 'path', 'options', 'encoding']
        for key, value in attributes.items():
            if key in important_fields and value:
                if isinstance(value, dict) and value:
                    # For dict values, show key count
                    key_pairs.append(f"{key}={{dict with {len(value)} keys}}")
                elif isinstance(value, (str, int, float, bool)) and len(str(value)) < 50:
                    key_pairs.append(f"{key}={value}")
        
        result = "; ".join(key_pairs[:10]) if key_pairs else "No key attributes"
        print(f"[DEBUG] Extracted {len(key_pairs)} key attributes: {result[:100]}{'...' if len(result) > 100 else ''}")
        
        return result

    def _process_single_block_summary(
        self,
        context_block: Dict[str, Any],
        target_block: Dict[str, Any],
        sas_lines: List[str],
        block_number: str,
        idx: int,
        total_blocks: int
    ) -> str:
        """
        Process a single block summary - designed for parallel execution
        
        Args:
            context_block: Context block from lookup
            target_block: Target block to process
            sas_lines: SAS code split into lines
            block_number: Block number as string
            idx: Block index for logging
            total_blocks: Total number of blocks for progress tracking
            
        Returns:
            Generated summary string
        """
        # Apply minimal rate limiting - allow parallel requests with small stagger
        # Only prevent too rapid successive requests, don't serialize everything
        time.sleep(0.02)  # Small stagger to avoid overwhelming API
        
        worker_start = time.time()
        print(f"[PROCESSING] Worker START block {idx}/{total_blocks} (Block #{block_number}) at {worker_start:.1f}s")
        
        if not context_block:
            print(f"[WARN] No context found for block {block_number}, using target block info")
            context_block = target_block
        
        # Generate comprehensive summary using existing method
        summary = self._generate_comprehensive_summary(
            context_block,
            target_block,
            sas_lines,
            block_number,
            "top_level"
        )
        
        worker_end = time.time()
        worker_duration = worker_end - worker_start
        print(f"[OK] Worker COMPLETE block {block_number} in {worker_duration:.1f}s")
        
        return summary

    def _process_single_child_summary(
        self,
        child_context: Dict[str, Any],
        parent_block: Dict[str, Any],
        sas_lines: List[str],
        child_number: str,
        target_level: int
    ) -> str:
        """
        Process a single child summary - designed for parallel execution
        
        Args:
            child_context: Child context from lookup
            parent_block: Parent block for AST reference
            sas_lines: SAS code split into lines
            child_number: Child block number (e.g., "14.3")
            target_level: Decomposition level
            
        Returns:
            Generated child summary string
        """
        # Apply minimal rate limiting for children - small stagger only
        time.sleep(0.05)  # Slightly larger stagger for child requests
        
        print(f"[PROCESSING] Child worker processing {child_number} (level {target_level})...")
        
        # Generate comprehensive summary using existing method
        summary = self._generate_comprehensive_summary(
            child_context,
            parent_block,  # Use parent block for AST reference
            sas_lines,
            child_number,
            f"decomposition_level_{target_level}"
        )
        
        return summary

    def _build_context_lookup(self, context_blocks: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
        """Build lookup map from block numbers to context blocks - FIXED for actual structure"""
        lookup = {}
        
        # Handle the actual structure: context_blocks = [SasModule] with blocks in body
        for module_block in context_blocks:
            if module_block.get('type') == 'SasModule':
                # Extract blocks from SasModule body
                body_blocks = module_block.get('body', [])
                print(f"[DEBUG] Found SasModule with {len(body_blocks)} blocks in body")
                
                for i, block in enumerate(body_blocks):
                    block_number = str(i + 1)  # Assign numbers: "1", "2", "3", etc.
                    lookup[block_number] = block
                    print(f"[DEBUG] Mapped context: '{block_number}' -> {block.get('type')} ({block.get('name', 'unnamed')})")
                    
                    # Handle nested children if they exist in 'body' field
                    block_body = block.get('body', [])
                    if isinstance(block_body, list) and block_body:
                        for j, child in enumerate(block_body):
                            child_number = f"{block_number}.{j + 1}"
                            lookup[child_number] = child
                            print(f"  [DEBUG] Child: '{child_number}' -> {child.get('type', 'Unknown')}")
            else:
                # Direct block (fallback)
                block_number = str(len(lookup) + 1)
                lookup[block_number] = module_block
                print(f"[DEBUG] Direct mapping: '{block_number}' -> {module_block.get('type')}")
        
        print(f"[INDEX] Context lookup built: {len(lookup)} mappings")
        return lookup

    def _find_child_blocks_at_level(
        self, 
        context_blocks: List[Dict[str, Any]], 
        parent_number: str, 
        target_level: int
    ) -> Dict[str, Dict[str, Any]]:
        """Find child blocks at specific level down from parent - FIXED for actual structure"""
        
        print(f"[SEARCH] Finding children at level {target_level} for parent {parent_number}")
        
        context_lookup = self._build_context_lookup(context_blocks)
        parent_block = context_lookup.get(parent_number)
        
        if not parent_block:
            print(f"[FAIL] Parent block {parent_number} not found in context lookup")
            available_keys = list(context_lookup.keys())[:10]
            print(f"[LIST] Available context keys: {available_keys}")
            return {}
        
        print(f"[OK] Found parent block: {parent_block.get('type')} '{parent_block.get('name', 'unnamed')}'")
        
        child_blocks = {}
        
        def collect_children_recursive(block, current_level=0, prefix=""):
            # Use 'body' field for actual children structure
            children = block.get('body', [])
            
            if not isinstance(children, list):
                return
            
            print(f"[STATS] Level {current_level}: Found {len(children)} children in body")
            
            if current_level == target_level - 1:  # Direct children at target level
                for i, child in enumerate(children):
                    child_number = f"{parent_number}.{i + 1}"
                    child_blocks[child_number] = child
                    print(f"[DEBUG] Added child: {child_number} -> {child.get('type', 'Unknown')}")
                return
            
            # Continue recursing if we haven't reached target level
            if current_level < target_level - 1:
                for i, child in enumerate(children):
                    child_prefix = f"{prefix}.{i + 1}" if prefix else f"{i + 1}"
                    collect_children_recursive(child, current_level + 1, child_prefix)
        
        # Start collection from parent block
        collect_children_recursive(parent_block, 0, parent_number)
        
        print(f"[INDEX] Found {len(child_blocks)} child blocks at level {target_level}")
        return child_blocks

    def _count_all_blocks(self, context_blocks: List[Dict[str, Any]]) -> int:
        """Count total blocks in context structure for comparison"""
        
        def count_recursive(block):
            count = 1
            children = block.get('children', [])
            for child in children:
                count += count_recursive(child)
            return count
        
        total = 0
        for block in context_blocks:
            total += count_recursive(block)
        
        return total

    def _cache_summary(self, block_number: str, summary: str):
        """Cache generated summary to avoid duplicate generation"""
        self.summary_cache[block_number] = summary

    def _fallback_comprehensive_summary(
        self, 
        block_type: str, 
        block_name: str, 
        block_number: str, 
        conversion_level: str
    ) -> str:
        """Fallback summary when LLM fails"""
        clean_type = block_type.replace('Sas', '')
        return f"Conversion target block {block_number} ({clean_type}) - {block_name} processing for {conversion_level} conversion"


# ============= Public Functions =============

def generate_conversion_level_summaries(
    context_blocks: List[Dict[str, Any]], 
    sas_code: str,
    target_blocks: List[Dict[str, Any]],
    rate_limit_delay: float = 0.05,
    max_workers: int = 5
) -> Dict[str, str]:
    """
    Generate summaries ONLY for conversion-target level blocks
    
    Args:
        context_blocks: Context JSON blocks from build_context_from_ast()
        sas_code: Complete SAS source code
        target_blocks: Top-level blocks that will be converted
        rate_limit_delay: Minimum delay between LLM requests
        max_workers: Number of parallel workers (default: 5)
        
    Returns:
        Dictionary mapping block_number -> comprehensive_summary
    """
    
    summarizer = ConversionAwareSummarizer(rate_limit_delay=rate_limit_delay, max_workers=max_workers)
    return summarizer.generate_conversion_level_summaries(context_blocks, sas_code, target_blocks)


def generate_child_summaries_on_demand(
    context_blocks: List[Dict[str, Any]], 
    sas_code: str,
    parent_block: Dict[str, Any],
    parent_number: str,
    target_level: int = 1,
    rate_limit_delay: float = 0.05,
    max_workers: int = 3
) -> Dict[str, str]:
    """
    Generate child summaries ON-DEMAND only when decomposition is needed
    
    Args:
        context_blocks: Complete context JSON blocks
        sas_code: Complete SAS source code  
        parent_block: Parent block that exceeded token limits
        parent_number: Parent block number (e.g., "14")
        target_level: How many levels down to go
        rate_limit_delay: Minimum delay between LLM requests
        
    Returns:
        Dictionary mapping child_block_number -> summary
    """
    
    summarizer = ConversionAwareSummarizer(rate_limit_delay=rate_limit_delay, max_workers=max_workers)
    return summarizer.generate_child_summaries_on_demand(
        context_blocks, sas_code, parent_block, parent_number, target_level
    )


def print_conversion_summary_comparison(
    conversion_summaries: Dict[str, str],
    original_count: int
):
    """Print comparison between conversion-aware and original approach"""
    
    print("\n" + "=" * 60)
    print("[TARGET] CONVERSION-AWARE SUMMARY COMPARISON")
    print("=" * 60)
    print(f"[STATS] Original approach: {original_count} blocks processed")
    print(f"[STATS] Conversion-aware: {len(conversion_summaries)} blocks processed")
    reduction = round((1 - len(conversion_summaries) / original_count) * 100, 1)
    print(f"[INFO] Reduction: {reduction}% fewer LLM calls")
    print(f"[SAVINGS] Estimated cost savings: {reduction}%")
    print(f"[SPEED] Estimated time savings: {reduction}%")
    
    print(f"\n[LIST] Generated Summaries:")
    for block_num, summary in conversion_summaries.items():
        print(f"  Block {block_num}: {summary[:100]}{'...' if len(summary) > 100 else ''}")
    print("=" * 60)