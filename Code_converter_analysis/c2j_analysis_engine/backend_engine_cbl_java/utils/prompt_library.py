import json
class PromptLibrary:
    """Library of conversion prompts"""

    def build_conversion_prompt(self, sas_ast, block_analysis, global_context, idioms_map):
        """Build comprehensive conversion prompt"""
        return f'''
    You are an expert SAS-to-PySpark code conversion assistant with deep understanding of SAS execution semantics.

    ## Context
    You are provided with:
    1. **SAS AST JSON** -> Represents the parsed structure of SAS code (all DATA steps, PROC steps, macros, IF/ELSE, loops, LIBNAME, etc.).
    2. **Hierarchical Block Analysis** -> Expert semantic analysis showing step-by-step execution flow and SAS-specific behaviors (PDV processing, implicit OUTPUT, variable scoping, etc.).
    3. **SAS-to-PySpark Idioms Mapping** -> A comprehensive mapping of SAS constructs to their PySpark equivalents, best practices, and few-shot examples.
    4. **Global Context** -> Global variables, macro variables, and library references for resolving missing references.

    Your task is to:
    - Read the SAS AST structure for syntactic accuracy.
    - **USE THE HIERARCHICAL BLOCK ANALYSIS AS YOUR PRIMARY SEMANTIC GUIDE** - it provides expert understanding of what each block and sub-block does step-by-step.
    - Convert into **idiomatic PySpark DataFrame API code**, preserving SAS intent and execution semantics.
    - Use the provided idioms strictly for translation consistency.
    - Resolve missing references using the global context.

    ---

    ### **HIERARCHICAL BLOCK ANALYSIS (Your Primary Semantic Guide)**:
    {block_analysis}

    ### **Conversion Guidelines (Follow the Block Analysis for Semantic Understanding)**
    - **Use the block analysis above to understand the PURPOSE and EXECUTION FLOW of each operation before converting**
    - **Data Step -> DataFrame transformations**
        - Use `spark.table()` or `spark.read` to read datasets.
        - Replace `SET`, `MERGE`, `BY`, `WHERE`, `KEEP`, `DROP`, `RENAME` as per idioms.
        - Implement FIRST./LAST. using **Window functions**.
        - Follow PDV processing logic shown in block analysis.
    - **PROC Steps -> DataFrame + Spark SQL**
        - PROC SORT -> `orderBy`
        - PROC MEANS/SUMMARY -> `groupBy().agg()`
        - PROC SQL -> `spark.sql` or equivalent DataFrame ops.
    - **Macros -> Python Functions**
        - SAS `%MACRO` -> Python `def function()`.
        - Macro calls -> direct Python function calls.
    - **IF / ELSE / DO statements**
        - Convert to `withColumn(F.when().otherwise())` chains.
        - Subsetting IF -> `df.filter()`.
    - **LIBNAME Handling**
        - Replace LIBNAME with Spark read/write paths or JDBC connections.

    ### Input SAS AST (Syntactic Structure):
    {json.dumps(sas_ast, indent=2)}

    ### Idioms Mapping:
    {json.dumps(idioms_map, indent=2)}

    ### Global Context:
    {json.dumps(global_context, indent=2)}

    ### Output Format:
    from pyspark.sql import SparkSession, functions as F, Window as W
    spark = SparkSession.builder.getOrCreate()

    **IMPORTANT**: Use the hierarchical block analysis above to understand the semantic intent of each operation. The analysis provides expert SAS knowledge about PDV processing, variable scoping, implicit behaviors, and execution flow. Convert each step according to its semantic purpose as described in the analysis.

    Do not include any markdown formatting, backticks, or repeated comments in your output.
    Only output valid Python PySpark code corresponding to the provided AST and semantic analysis.

    '''