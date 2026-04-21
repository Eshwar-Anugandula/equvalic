package com.company.cobolconversion.main;

import org.springframework.boot.CommandLineRunner;
import org.springframework.context.annotation.Profile;
import org.springframework.stereotype.Component;
import org.springframework.beans.factory.annotation.Autowired;
import com.company.util.service.OrdvalService;
import com.company.cobolconversion.shared.dto.OrdvalProgramContext;

/**
 * JCL-ordered batch runner: executes programs in batch_schedule.sequence order.
 * Generated from unified/batch_schedule.json and each program's analysis/batch_<name>/jcl_metadata.json.
 * One step per program, in JCL order.
 *
 * <p>Excluded when the {@code test} profile is active (see generated {@code @SpringBootTest}).
 */
@Component
@Profile("!test")
public class JclBatchRunner implements CommandLineRunner {

    @Autowired
    private OrdvalService ordvalService;

    @Override
    public void run(String... args) throws Exception {
        System.out.println("==========================================");
        System.out.println("Starting JCL batch execution");
        System.out.println("==========================================");

        // Step: ORDVAL (ORDVAL)
        System.out.println("Running step: ORDVAL");
        {
            OrdvalProgramContext ctx = new OrdvalProgramContext();
            ordvalService.execute(ctx);
        }
        System.out.println("Completed step: ORDVAL");

        System.out.println("==========================================");
        System.out.println("JCL batch execution completed successfully");
        System.out.println("==========================================");
    }
}