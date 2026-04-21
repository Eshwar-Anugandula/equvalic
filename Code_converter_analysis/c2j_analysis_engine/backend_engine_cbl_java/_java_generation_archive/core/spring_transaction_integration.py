"""
Spring Transaction Integration for CICS

Provides Spring Transaction management patterns for CICS transaction boundaries,
including JTA integration and transaction propagation handling.
"""

from __future__ import annotations
from typing import Dict, Any, List, Optional, Set
from dataclasses import dataclass
from enum import Enum

from .advanced_ir_models import (
    CicsCommand, CicsCommandType, TransactionBoundary, CicsIR
)


class TransactionPropagation(str, Enum):
    """Spring Transaction propagation types"""
    REQUIRED = "REQUIRED"
    REQUIRES_NEW = "REQUIRES_NEW"
    SUPPORTS = "SUPPORTS"
    NOT_SUPPORTED = "NOT_SUPPORTED"
    NEVER = "NEVER"
    MANDATORY = "MANDATORY"


class TransactionIsolation(str, Enum):
    """Spring Transaction isolation levels"""
    DEFAULT = "DEFAULT"
    READ_UNCOMMITTED = "READ_UNCOMMITTED"
    READ_COMMITTED = "READ_COMMITTED"
    REPEATABLE_READ = "REPEATABLE_READ"
    SERIALIZABLE = "SERIALIZABLE"


@dataclass
class TransactionConfiguration:
    """Configuration for Spring Transaction"""
    propagation: TransactionPropagation = TransactionPropagation.REQUIRED
    isolation: TransactionIsolation = TransactionIsolation.DEFAULT
    read_only: bool = False
    timeout: int = -1  # Default timeout
    rollback_for: List[str] = None
    no_rollback_for: List[str] = None
    
    def __post_init__(self):
        if self.rollback_for is None:
            self.rollback_for = ["Exception.class"]
        if self.no_rollback_for is None:
            self.no_rollback_for = []


class SpringTransactionIntegrator:
    """Integrates CICS transaction patterns with Spring Transaction management"""
    
    def __init__(self, base_package: str = "com.company.cobol"):
        self.base_package = base_package
        self.transaction_configs: Dict[str, TransactionConfiguration] = {}
    
    def analyze_cics_transaction_patterns(self, cics_ir: CicsIR) -> Dict[str, TransactionConfiguration]:
        """Analyze CICS IR to determine appropriate Spring Transaction configurations"""
        configs = {}
        
        # Analyze transaction boundaries
        for i, boundary in enumerate(cics_ir.transaction_boundaries):
            config_name = f"transaction_boundary_{i}"
            config = self._create_transaction_config_for_boundary(boundary)
            configs[config_name] = config
        
        # Analyze individual commands for transaction requirements
        for command in cics_ir.commands:
            if self._requires_transaction_config(command):
                config_name = f"command_{command.command_type.value.lower()}_{command.line_number}"
                config = self._create_transaction_config_for_command(command)
                configs[config_name] = config
        
        self.transaction_configs = configs
        return configs
    
    def _create_transaction_config_for_boundary(self, boundary: TransactionBoundary) -> TransactionConfiguration:
        """Create transaction configuration for a CICS transaction boundary"""
        config = TransactionConfiguration()
        
        # Determine propagation based on boundary characteristics
        if boundary.is_pseudo_conversational:
            # Pseudo-conversational transactions need new transaction for each interaction
            config.propagation = TransactionPropagation.REQUIRES_NEW
        else:
            # Normal CICS transactions
            config.propagation = TransactionPropagation.REQUIRED
        
        # Set isolation based on CICS characteristics
        config.isolation = TransactionIsolation.READ_COMMITTED  # CICS default
        
        # Configure rollback behavior
        if boundary.rollback_commands:
            config.rollback_for = ["Exception.class", "CicsOperationException.class"]
        
        return config
    
    def _create_transaction_config_for_command(self, command: CicsCommand) -> TransactionConfiguration:
        """Create transaction configuration for individual CICS command"""
        config = TransactionConfiguration()
        
        # Configure based on command type
        if command.command_type in [CicsCommandType.READ]:
            config.read_only = True
            config.propagation = TransactionPropagation.SUPPORTS
        
        elif command.command_type in [CicsCommandType.WRITE, CicsCommandType.REWRITE, CicsCommandType.DELETE]:
            config.read_only = False
            config.propagation = TransactionPropagation.REQUIRED
        
        elif command.command_type == CicsCommandType.LINK:
            # CICS LINK should propagate existing transaction
            config.propagation = TransactionPropagation.REQUIRED
        
        elif command.command_type == CicsCommandType.XCTL:
            # CICS XCTL transfers control, might need new transaction
            config.propagation = TransactionPropagation.REQUIRES_NEW
        
        elif command.command_type == CicsCommandType.SYNCPOINT:
            # Explicit commit point
            config.propagation = TransactionPropagation.REQUIRED
        
        elif command.command_type == CicsCommandType.ROLLBACK:
            # Explicit rollback
            config.propagation = TransactionPropagation.REQUIRED
            config.rollback_for = ["Exception.class"]
        
        return config
    
    def _requires_transaction_config(self, command: CicsCommand) -> bool:
        """Check if command requires specific transaction configuration"""
        transaction_commands = [
            CicsCommandType.READ, CicsCommandType.WRITE, CicsCommandType.REWRITE,
            CicsCommandType.DELETE, CicsCommandType.LINK, CicsCommandType.XCTL,
            CicsCommandType.SYNCPOINT, CicsCommandType.ROLLBACK
        ]
        return command.command_type in transaction_commands
    
    def generate_transaction_annotations(self, config: TransactionConfiguration) -> str:
        """Generate Spring @Transactional annotation with configuration"""
        annotation_parts = ["@Transactional"]
        
        params = []
        
        # Add propagation if not default
        if config.propagation != TransactionPropagation.REQUIRED:
            params.append(f"propagation = Propagation.{config.propagation.value}")
        
        # Add isolation if not default
        if config.isolation != TransactionIsolation.DEFAULT:
            params.append(f"isolation = Isolation.{config.isolation.value}")
        
        # Add read-only if true
        if config.read_only:
            params.append("readOnly = true")
        
        # Add timeout if specified
        if config.timeout > 0:
            params.append(f"timeout = {config.timeout}")
        
        # Add rollback configuration
        if config.rollback_for:
            rollback_classes = ", ".join(f"{cls}" for cls in config.rollback_for)
            params.append(f"rollbackFor = {{{rollback_classes}}}")
        
        if config.no_rollback_for:
            no_rollback_classes = ", ".join(f"{cls}" for cls in config.no_rollback_for)
            params.append(f"noRollbackFor = {{{no_rollback_classes}}}")
        
        # Combine annotation with parameters
        if params:
            annotation_parts[0] += f"({', '.join(params)})"
        
        return annotation_parts[0]
    
    def generate_transaction_manager_config(self) -> str:
        """Generate Spring Transaction Manager configuration"""
        return f"""package {self.base_package}.config;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.transaction.annotation.EnableTransactionManagement;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.orm.jpa.JpaTransactionManager;
import jakarta.persistence.EntityManagerFactory;

/**
 * Spring Transaction Configuration for CICS Operations
 * 
 * Configures transaction management to handle CICS transaction semantics:
 * - CICS SYNCPOINT -> Spring commit
 * - CICS ROLLBACK -> Spring rollback
 * - CICS transaction boundaries -> Spring @Transactional methods
 */
@Configuration
@EnableTransactionManagement
public class CicsTransactionConfig {{

    /**
     * JPA Transaction Manager for CICS file operations
     */
    @Bean
    public PlatformTransactionManager transactionManager(EntityManagerFactory entityManagerFactory) {{
        JpaTransactionManager transactionManager = new JpaTransactionManager();
        transactionManager.setEntityManagerFactory(entityManagerFactory);
        
        // Configure for CICS-like behavior
        transactionManager.setDefaultTimeout(30); // 30 second default timeout
        transactionManager.setRollbackOnCommitFailure(true);
        
        return transactionManager;
    }}
    
    /**
     * Transaction template for programmatic transaction management
     * Used for complex CICS transaction patterns
     */
    @Bean
    public org.springframework.transaction.support.TransactionTemplate transactionTemplate(
            PlatformTransactionManager transactionManager) {{
        org.springframework.transaction.support.TransactionTemplate template = 
            new org.springframework.transaction.support.TransactionTemplate(transactionManager);
        
        // Configure for CICS semantics
        template.setPropagationBehavior(org.springframework.transaction.TransactionDefinition.PROPAGATION_REQUIRED);
        template.setIsolationLevel(org.springframework.transaction.TransactionDefinition.ISOLATION_READ_COMMITTED);
        template.setTimeout(30);
        
        return template;
    }}
}}"""
    
    def generate_cics_transaction_service(self) -> str:
        """Generate CICS Transaction Service for explicit transaction control"""
        return f"""package {self.base_package}.services;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.interceptor.TransactionAspectSupport;
import org.springframework.transaction.support.TransactionTemplate;
import jakarta.persistence.EntityManager;
import java.util.function.Supplier;

/**
 * CICS Transaction Service
 * 
 * Provides explicit transaction control methods that mirror CICS transaction commands:
 * - cicsSyncpoint() -> commits current transaction
 * - cicsRollback() -> rolls back current transaction
 * - executeInNewTransaction() -> CICS XCTL equivalent
 */
@Service
public class CicsTransactionService {{

    @Autowired
    private EntityManager entityManager;
    
    @Autowired
    private TransactionTemplate transactionTemplate;

    /**
     * CICS SYNCPOINT equivalent - commits current transaction
     * 
     * In CICS: EXEC CICS SYNCPOINT END-EXEC
     * In Spring: Flush changes and let Spring commit at method boundary
     */
    @Transactional
    public void cicsSyncpoint() {{
        try {{
            // Flush pending changes to database
            entityManager.flush();
            
            // Spring will commit the transaction when method completes
            // This method serves as an explicit commit point marker
            
        }} catch (Exception e) {{
            // Force rollback on error
            TransactionAspectSupport.currentTransactionStatus().setRollbackOnly();
            throw new CicsTransactionException("CICS SYNCPOINT failed", e);
        }}
    }}

    /**
     * CICS ROLLBACK equivalent - rolls back current transaction
     * 
     * In CICS: EXEC CICS ROLLBACK END-EXEC
     * In Spring: Mark transaction for rollback
     */
    @Transactional
    public void cicsRollback() {{
        try {{
            // Mark current transaction for rollback
            TransactionAspectSupport.currentTransactionStatus().setRollbackOnly();
            
        }} catch (Exception e) {{
            throw new CicsTransactionException("CICS ROLLBACK failed", e);
        }}
    }}

    /**
     * Execute operation in new transaction (CICS XCTL equivalent)
     * 
     * In CICS: EXEC CICS XCTL PROGRAM(name) END-EXEC
     * In Spring: Execute in new transaction context
     */
    public <T> T executeInNewTransaction(Supplier<T> operation) {{
        return transactionTemplate.execute(status -> {{
            try {{
                return operation.get();
            }} catch (Exception e) {{
                status.setRollbackOnly();
                throw new CicsTransactionException("Transaction failed", e);
            }}
        }});
    }}

    /**
     * Execute operation with specific transaction configuration
     */
    public <T> T executeWithConfig(Supplier<T> operation, TransactionConfiguration config) {{
        // Create transaction template with specific configuration
        org.springframework.transaction.support.TransactionTemplate template = 
            new org.springframework.transaction.support.TransactionTemplate(transactionTemplate.getTransactionManager());
        
        // Apply configuration
        template.setPropagationBehavior(getPropagationBehavior(config.propagation));
        template.setIsolationLevel(getIsolationLevel(config.isolation));
        template.setReadOnly(config.read_only);
        if (config.timeout > 0) {{
            template.setTimeout(config.timeout);
        }}
        
        return template.execute(status -> {{
            try {{
                return operation.get();
            }} catch (Exception e) {{
                status.setRollbackOnly();
                throw new CicsTransactionException("Configured transaction failed", e);
            }}
        }});
    }}
    
    private int getPropagationBehavior(TransactionPropagation propagation) {{
        switch (propagation) {{
            case REQUIRED: return org.springframework.transaction.TransactionDefinition.PROPAGATION_REQUIRED;
            case REQUIRES_NEW: return org.springframework.transaction.TransactionDefinition.PROPAGATION_REQUIRES_NEW;
            case SUPPORTS: return org.springframework.transaction.TransactionDefinition.PROPAGATION_SUPPORTS;
            case NOT_SUPPORTED: return org.springframework.transaction.TransactionDefinition.PROPAGATION_NOT_SUPPORTED;
            case NEVER: return org.springframework.transaction.TransactionDefinition.PROPAGATION_NEVER;
            case MANDATORY: return org.springframework.transaction.TransactionDefinition.PROPAGATION_MANDATORY;
            default: return org.springframework.transaction.TransactionDefinition.PROPAGATION_REQUIRED;
        }}
    }}
    
    private int getIsolationLevel(TransactionIsolation isolation) {{
        switch (isolation) {{
            case READ_UNCOMMITTED: return org.springframework.transaction.TransactionDefinition.ISOLATION_READ_UNCOMMITTED;
            case READ_COMMITTED: return org.springframework.transaction.TransactionDefinition.ISOLATION_READ_COMMITTED;
            case REPEATABLE_READ: return org.springframework.transaction.TransactionDefinition.ISOLATION_REPEATABLE_READ;
            case SERIALIZABLE: return org.springframework.transaction.TransactionDefinition.ISOLATION_SERIALIZABLE;
            default: return org.springframework.transaction.TransactionDefinition.ISOLATION_DEFAULT;
        }}
    }}
}}

/**
 * Exception for CICS transaction operations
 */
class CicsTransactionException extends RuntimeException {{
    public CicsTransactionException(String message) {{
        super(message);
    }}
    
    public CicsTransactionException(String message, Throwable cause) {{
        super(message, cause);
    }}
}}

/**
 * Transaction configuration class for programmatic configuration
 */
class TransactionConfiguration {{
    public final TransactionPropagation propagation;
    public final TransactionIsolation isolation;
    public final boolean read_only;
    public final int timeout;
    
    public TransactionConfiguration(TransactionPropagation propagation, 
                                  TransactionIsolation isolation,
                                  boolean read_only, 
                                  int timeout) {{
        this.propagation = propagation;
        this.isolation = isolation;
        this.read_only = read_only;
        this.timeout = timeout;
    }}
}}"""
    
    def generate_jta_configuration(self) -> str:
        """Generate JTA configuration for distributed transactions"""
        return f"""package {self.base_package}.config;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Profile;
import org.springframework.transaction.jta.JtaTransactionManager;
import org.springframework.boot.jta.atomikos.AtomikosDataSourceBean;

import javax.sql.DataSource;
import java.util.Properties;

/**
 * JTA Configuration for CICS Distributed Transactions
 * 
 * Enables distributed transaction support for CICS operations that span
 * multiple resources (databases, message queues, etc.)
 */
@Configuration
@Profile("jta")  // Only active when 'jta' profile is enabled
public class CicsJtaConfig {{

    /**
     * JTA Transaction Manager using Atomikos
     */
    @Bean
    public JtaTransactionManager jtaTransactionManager() {{
        return new JtaTransactionManager();
    }}

    /**
     * XA DataSource for distributed transactions
     */
    @Bean
    public DataSource jtaDataSource() {{
        AtomikosDataSourceBean dataSource = new AtomikosDataSourceBean();
        dataSource.setUniqueResourceName("cicsDataSource");
        dataSource.setXaDataSourceClassName("org.postgresql.xa.PGXADataSource");
        
        Properties props = new Properties();
        props.setProperty("url", "${{spring.datasource.url}}");
        props.setProperty("user", "${{spring.datasource.username}}");
        props.setProperty("password", "${{spring.datasource.password}}");
        dataSource.setXaProperties(props);
        
        dataSource.setMinPoolSize(5);
        dataSource.setMaxPoolSize(20);
        dataSource.setBorrowConnectionTimeout(30);
        
        return dataSource;
    }}
}}"""
    
    def generate_transaction_aspect(self) -> str:
        """Generate custom transaction aspect for CICS-specific behavior"""
        return f"""package {self.base_package}.aspects;

import org.aspectj.lang.ProceedingJoinPoint;
import org.aspectj.lang.annotation.Around;
import org.aspectj.lang.annotation.Aspect;
import org.springframework.stereotype.Component;
import org.springframework.transaction.interceptor.TransactionAspectSupport;
import java.lang.reflect.Method;

/**
 * CICS Transaction Aspect
 * 
 * Provides additional transaction behavior specific to CICS operations:
 * - Automatic RESP code setting on transaction failure
 * - CICS-style error handling
 * - Transaction timing and logging
 */
@Aspect
@Component
public class CicsTransactionAspect {{

    /**
     * Around advice for methods annotated with @CicsTransactional
     */
    @Around("@annotation(cicsTransactional)")
    public Object handleCicsTransaction(ProceedingJoinPoint joinPoint, 
                                      CicsTransactional cicsTransactional) throws Throwable {{
        
        long startTime = System.currentTimeMillis();
        String methodName = joinPoint.getSignature().getName();
        
        try {{
            // Execute the method
            Object result = joinPoint.proceed();
            
            // Log successful transaction
            long duration = System.currentTimeMillis() - startTime;
            logTransactionSuccess(methodName, duration);
            
            return result;
            
        }} catch (Exception e) {{
            // Handle CICS-style error processing
            handleCicsTransactionError(joinPoint, e, cicsTransactional);
            throw e;
        }}
    }}
    
    private void handleCicsTransactionError(ProceedingJoinPoint joinPoint, 
                                          Exception e, 
                                          CicsTransactional annotation) {{
        
        // Set RESP code if method has RESP parameter
        setRespCodeIfPresent(joinPoint, e);
        
        // Log transaction failure
        String methodName = joinPoint.getSignature().getName();
        logTransactionFailure(methodName, e);
        
        // Mark transaction for rollback if configured
        if (annotation.rollbackOnError()) {{
            TransactionAspectSupport.currentTransactionStatus().setRollbackOnly();
        }}
    }}
    
    private void setRespCodeIfPresent(ProceedingJoinPoint joinPoint, Exception e) {{
        // Look for RESP parameter in method arguments
        Object[] args = joinPoint.getArgs();
        Method method = ((org.aspectj.lang.reflect.MethodSignature) joinPoint.getSignature()).getMethod();
        
        // Implementation would check for CobolField parameters and set RESP codes
        // This is a simplified version
    }}
    
    private void logTransactionSuccess(String methodName, long duration) {{
        System.out.println(String.format("CICS Transaction [%s] completed successfully in %d ms", 
                                        methodName, duration));
    }}
    
    private void logTransactionFailure(String methodName, Exception e) {{
        System.err.println(String.format("CICS Transaction [%s] failed: %s", 
                                        methodName, e.getMessage()));
    }}
}}

/**
 * Custom annotation for CICS transactional methods
 */
@java.lang.annotation.Target(java.lang.annotation.ElementType.METHOD)
@java.lang.annotation.Retention(java.lang.annotation.RetentionPolicy.RUNTIME)
@interface CicsTransactional {{
    boolean rollbackOnError() default true;
    String respField() default "";
    int timeoutSeconds() default 30;
}}"""
    
    def get_required_dependencies(self) -> List[str]:
        """Get Maven dependencies required for Spring Transaction integration"""
        return [
            "org.springframework:spring-tx",
            "org.springframework:spring-orm", 
            "org.springframework.boot:spring-boot-starter-data-jpa",
            "org.springframework:spring-aspects",  # For @Transactional AOP
            "com.atomikos:transactions-spring-boot-starter",  # For JTA (optional)
        ]
    
    def get_required_imports(self) -> Set[str]:
        """Get Java imports required for Spring Transaction integration"""
        return {
            "org.springframework.transaction.annotation.Transactional",
            "org.springframework.transaction.annotation.Propagation",
            "org.springframework.transaction.annotation.Isolation",
            "org.springframework.transaction.interceptor.TransactionAspectSupport",
            "org.springframework.transaction.support.TransactionTemplate",
            "org.springframework.transaction.PlatformTransactionManager",
            "jakarta.persistence.EntityManager"
        }