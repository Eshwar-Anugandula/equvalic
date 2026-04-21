import textwrap
from typing import Dict, Any, List

class SpringBatchGenerator:
    """
    Generates Spring Batch specific artifacts:
    1. Job Configuration (The 'Driver')
    2. ItemProcessor (The 'Business Logic')
    3. Reader/Writer definitions
    """

    def generate_batch_config(self, blueprint: Dict[str, Any], package_name: str) -> Dict[str, str]:
        """
        Generates the @Configuration class that wires the Job, Step, Reader, Processor, and Writer.
        """
        job_info = blueprint.get("batch_jobs", [])[0]
        job_name = job_info.get("job_name", "BatchJob")
        step_name = job_info.get("steps", ["step1"])[0]
        
        # Identify the processor method from the blueprint
        processor_class_name = self._find_processor_class_name(blueprint)
        
        # Heuristic: Identify Input/Output types based on Entity names
        # In a real impl, this comes from the IR IO Section
        input_type = self._guess_input_type(blueprint)
        output_type = self._guess_output_type(blueprint)

        class_content = f"""package {package_name}.config;

import {package_name}.batch.{processor_class_name};
import {package_name}.model.{input_type};
import {package_name}.model.{output_type};
import org.springframework.batch.core.Job;
import org.springframework.batch.core.Step;
import org.springframework.batch.core.job.builder.JobBuilder;
import org.springframework.batch.core.repository.JobRepository;
import org.springframework.batch.core.step.builder.StepBuilder;
import org.springframework.batch.item.ItemReader;
import org.springframework.batch.item.ItemWriter;
import org.springframework.batch.item.file.FlatFileItemReader;
import org.springframework.batch.item.file.FlatFileItemWriter;
import org.springframework.batch.item.file.builder.FlatFileItemReaderBuilder;
import org.springframework.batch.item.file.builder.FlatFileItemWriterBuilder;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.core.io.FileSystemResource;
import org.springframework.transaction.PlatformTransactionManager;

@Configuration
public class BatchConfig {{

    @Bean
    public Job {self._to_camel_case(job_name)}(JobRepository jobRepository, Step step1) {{
        return new JobBuilder("{job_name}", jobRepository)
                .start(step1)
                .build();
    }}

    @Bean
    public Step step1(JobRepository jobRepository, 
                      PlatformTransactionManager transactionManager,
                      ItemReader<{input_type}> reader,
                      {processor_class_name} processor,
                      ItemWriter<{output_type}> writer) {{
        return new StepBuilder("{step_name}", jobRepository)
                .<{input_type}, {output_type}>chunk(100)
                .reader(reader)
                .processor(processor)
                .writer(writer)
                .transactionManager(transactionManager)
                .build();
    }}

    @Bean
    public FlatFileItemReader<{input_type}> reader() {{
        // TODO: Configure fixed-length tokenizer based on COBOL layouts
        return new FlatFileItemReaderBuilder<{input_type}>()
                .name("{self._to_camel_case(input_type)}Reader")
                .resource(new FileSystemResource("input_data.txt"))
                .fixedLength()
                # .columns(new Range[]{{new Range(1, 10), new Range(11, 20)}}) 
                .targetType({input_type}.class)
                .build();
    }}

    @Bean
    public FlatFileItemWriter<{output_type}> writer() {{
        return new FlatFileItemWriterBuilder<{output_type}>()
                .name("{self._to_camel_case(output_type)}Writer")
                .resource(new FileSystemResource("output_data.txt"))
                .formatted() # TODO: format string based on COBOL PIC
                .build();
    }}
}}
"""
        return {f"{job_name}Config": class_content}

    def generate_item_processor(self, blueprint: Dict[str, Any], package_name: str) -> Dict[str, str]:
        """
        Generates the ItemProcessor class that delegates to the Service layer.
        This maintains separation between Spring Batch framework and business logic.
        """
        # Find the processor service from blueprint
        processor_service = self._find_processor_service(blueprint)
        
        if not processor_service:
            print("[WARN] No processor service found in blueprint, skipping ItemProcessor generation")
            return {}

        # Generate processor class that wraps the service
        class_name = "BatchItemProcessor"
        service_name = processor_service.get("name", "ProcessingService")
        service_var = self._to_camel_case(service_name)
        
        # Find the main processing method
        process_method = self._find_process_method(processor_service)
        method_name = process_method.get("name", "process")
        
        input_type = self._guess_input_type(blueprint)
        output_type = self._guess_output_type(blueprint)
        
        # Generate ItemProcessor that delegates to service
        class_content = f"""package {package_name}.batch;

import {package_name}.model.{input_type};
import {package_name}.model.{output_type};
import {package_name}.service.{service_name};
import org.springframework.batch.item.ItemProcessor;
import org.springframework.stereotype.Component;

/**
 * Spring Batch ItemProcessor that delegates to the service layer.
 * This maintains separation between batch framework and business logic.
 * 
 * Mapped from COBOL paragraph: {process_method.get('mapped_from_paragraph', 'N/A')}
 */
@Component
public class {class_name} implements ItemProcessor<{input_type}, {output_type}> {{

    private final {service_name} {service_var};
    
    public {class_name}({service_name} {service_var}) {{
        this.{service_var} = {service_var};
    }}

    @Override
    public {output_type} process({input_type} item) throws Exception {{
        // Delegate to service layer for business logic
        return {service_var}.{method_name}(item);
    }}
}}
"""
        return {class_name: class_content}
    
    def _find_processor_service(self, blueprint: Dict[str, Any]) -> Dict[str, Any]:
        """
        Find the service that should be used for batch processing.
        Looks for services with ITEM_PROCESSOR role or returns the first service.
        """
        services = blueprint.get("services", [])
        
        # First, look for a service with ITEM_PROCESSOR method
        for svc in services:
            if any(m.get("role") == "ITEM_PROCESSOR" for m in svc.get("methods", [])):
                return svc
        
        # Fallback: return first service if any exist
        if services:
            return services[0]
        
        return {}
    
    def _find_process_method(self, service: Dict[str, Any]) -> Dict[str, Any]:
        """
        Find the method marked as ITEM_PROCESSOR or return the first method.
        
        Args:
            service: Service dictionary from blueprint
            
        Returns:
            Method dictionary with name and mapped_from_paragraph
        """
        methods = service.get("methods", [])
        
        # Look for method with ITEM_PROCESSOR role
        for method in methods:
            if method.get("role") == "ITEM_PROCESSOR":
                return method
        
        # Fallback to first method
        if methods:
            return methods[0]
        
        # Return empty dict if no methods
        return {"name": "process", "mapped_from_paragraph": "N/A"}

    # --- Helpers ---
    def _find_processor_class_name(self, blueprint):
        for svc in blueprint.get("services", []):
            if "ItemProcessor" in svc.get("name", ""):
                return svc["name"]
        return "BusinessItemProcessor"

    def _guess_input_type(self, blueprint):
        # In reality, check 'mapped_from_record' against IR Input File
        entities = blueprint.get("entities", [])
        if entities: return entities[0]["name"]
        return "InputRecord"

    def _guess_output_type(self, blueprint):
        entities = blueprint.get("entities", [])
        if len(entities) > 1: return entities[1]["name"]
        return "OutputRecord"

    def _to_camel_case(self, s):
        parts = s.split("_") # Simple split, can use regex
        return parts[0].lower() + "".join(p.capitalize() for p in parts[1:])