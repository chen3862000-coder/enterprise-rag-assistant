package com.acme.rag.evaluation;

import java.nio.file.Path;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

/** Local capture settings; external suites use hash-bound sign-off and corpus-manifest sidecars. */
@Component
public record AnswerQualityCaptureOptions(
        @Value("${app.evaluation.answer-capture.output:}") String output,
        @Value("${app.evaluation.answer-capture.suite:}") String suite,
        @Value("${app.evaluation.answer-capture.corpus-manifest:}") String corpusManifest,
        @Value("${app.evaluation.answer-capture.execute:false}") boolean execute,
        @Value("${app.evaluation.answer-capture.approval-fingerprint:}") String approvalFingerprint) {

    /** Resolves the optional artifact path without exposing or normalizing case content. */
    public String outputPath() {
        return output.isBlank() ? "" : Path.of(output).toAbsolutePath().normalize().toString();
    }

    /** Resolves an optional external JSONL suite path. */
    public Path suitePath() {
        return suite.isBlank() ? null : Path.of(suite).toAbsolutePath().normalize();
    }

    /** Resolves the hash-bound sidecar adjacent to the external JSONL file. */
    public Path signoffPath() {
        Path suitePath = suitePath();
        if (suitePath == null) {
            return null;
        }
        Path name = suitePath.getFileName();
        if (name == null) {
            throw new IllegalArgumentException("External answer-quality suite path must name a file");
        }
        String fileName = name.toString();
        if (!fileName.endsWith(".jsonl")) {
            throw new IllegalArgumentException("External answer-quality suite must use a .jsonl filename");
        }
        return suitePath.resolveSibling(fileName.substring(0, fileName.length() - ".jsonl".length())
                + "-signoff.json");
    }

    /** Resolves an explicitly configured corpus manifest or the standard adjacent candidate manifest. */
    public Path corpusManifestPath() {
        if (!corpusManifest.isBlank()) {
            return Path.of(corpusManifest).toAbsolutePath().normalize();
        }
        Path suitePath = suitePath();
        return suitePath == null ? null : suitePath.resolveSibling("corpus-manifest-candidate.json");
    }
}
