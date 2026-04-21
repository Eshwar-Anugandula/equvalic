# Bugfix Requirements Document

## Introduction

The conversion status dashboard incorrectly shows programs as "Success" even when Maven compilation failed. This happens because `ConversionStatusService.get_conversion_status()` regenerates the status from scratch after the 5-minute cache TTL expires, discarding all enrichment data (conversion health card, gate stages, compilation failure status, diagnostics) that was previously written by `enrich_with_conversion_health_card()`. The regenerated status overwrites the enriched `conversion_status.json` on disk, causing all subsequent requests to see stripped-down data with no conversion gates, no health card, and no compilation failure information.

Concrete example: ORDINV has `compilation_status: "FAIL"` with 4 errors in `conversion_report.json`, but after cache expiry the UI shows it as "Success" with only analysis stages (Discovery, Preprocess, Parse, IR Generation, SQL Extraction, Summarization) and `output_counts.partial: 0, failed: 0`.

## Bug Analysis

### Current Behavior (Defect)

1.1 WHEN `get_conversion_status()` is called after the 5-minute cache expires for a project that has been through conversion enrichment THEN the system regenerates the status from scratch using only analysis artifacts, losing all conversion health card data, gate stages (Gate A/B/C/D), compilation failure status, and diagnostics

1.2 WHEN the status is regenerated from scratch after cache expiry THEN the system overwrites the enriched `conversion_status.json` on disk with the stripped-down version, destroying the enrichment permanently until a new conversion is triggered

1.3 WHEN the stripped-down status is served to the UI THEN programs with compilation failures (e.g., ORDINV with `compilation_status: "FAIL"` and 4 errors) are shown as "success" with `output_counts.partial: 0, failed: 0`

1.4 WHEN the stripped-down status is served to the UI THEN the `conversion_health_card` key is absent and no Gate D compilation stage exists in the per-file stages, making it impossible for the user to see conversion quality information

### Expected Behavior (Correct)

2.1 WHEN `get_conversion_status()` is called after the 5-minute cache expires for a project that has been through conversion enrichment THEN the system SHALL preserve or re-apply the conversion enrichment data (health card, gate stages, compilation status, diagnostics) so that the returned status reflects the true conversion outcome

2.2 WHEN the status is regenerated after cache expiry THEN the system SHALL NOT overwrite the enriched `conversion_status.json` with a stripped-down version that lacks conversion data

2.3 WHEN the regenerated status is served to the UI for programs with compilation failures THEN the system SHALL correctly report those programs as "partial" (or "failed") with accurate `output_counts` reflecting compilation results

2.4 WHEN the regenerated status is served to the UI THEN the system SHALL include the `conversion_health_card` key and per-file Gate A/B/C/D stages, diagnostics, and quality scores when conversion data exists

### Unchanged Behavior (Regression Prevention)

3.1 WHEN `get_conversion_status()` is called within the 5-minute cache window THEN the system SHALL CONTINUE TO return the cached enriched status without regeneration

3.2 WHEN `get_conversion_status()` is called for a project that has NOT been through conversion (analysis-only) THEN the system SHALL CONTINUE TO generate status from analysis artifacts as it does today, with no conversion enrichment applied

3.3 WHEN `enrich_with_conversion_health_card()` is called after a conversion completes THEN the system SHALL CONTINUE TO enrich the status with health card data, gate stages, diagnostics, and updated output counts, and save the result to disk

3.4 WHEN `get_conversion_status()` is called for a project with no cached status file THEN the system SHALL CONTINUE TO generate a fresh status from analysis artifacts and save it to disk

3.5 WHEN the cache expires for an analysis-only project (no `conversion_report.json` exists) THEN the system SHALL CONTINUE TO regenerate from analysis artifacts without attempting conversion enrichment
