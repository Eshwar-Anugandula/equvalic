package com.company.cobolconversion.main;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.boot.autoconfigure.domain.EntityScan;
import org.springframework.data.jpa.repository.config.EnableJpaRepositories;

/**
 * Main Spring Boot Application
 * Generated from COBOL to Java Conversion Engine V2.2
 *
 * scanBasePackages derived from enriched_manifest + group_id when provided;
 * otherwise default multi-module roots under base_package.
 */
@SpringBootApplication(scanBasePackages = {
    "com.company.cobolconversion.main",
    "com.company.shared.model",
    "com.company.util.service",
    "com.company.main.service",
    "com.company.cobolconversion.util.service",
    "com.company.cobolconversion.shared",
    "com.company.cobolconversion.shared.service",
    "com.company.cobolconversion.services"})
@EntityScan(basePackages = {
    "com.company.shared.model"})
@EnableJpaRepositories(basePackages = {
    "com.company.cobolconversion.shared.repository"})
public class MainApplication {

    public static void main(String[] args) {
        SpringApplication.run(MainApplication.class, args);
    }
}