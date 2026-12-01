package com.acme.rag.evaluation;

import java.io.BufferedWriter;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.PosixFilePermissions;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.HexFormat;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.boot.web.server.servlet.context.ServletWebServerApplicationContext;
import org.springframework.context.ApplicationContext;
import org.springframework.context.ConfigurableApplicationContext;
import org.springframework.stereotype.Component;
import tools.jackson.core.JacksonException;
import tools.jackson.databind.ObjectMapper;
import edu.umd.cs.findbugs.annotations.SuppressFBWarnings;

/** Local-only capture entrypoint; it requires loopback/ephemeral HTTP binding and a matching plan hash. */
@Component
@ConditionalOnProperty(name = "app.evaluation.answer-capture.enabled", havingValue = "true")
public final class AnswerQualityCaptureRunner implements ApplicationRunner {
    private final AnswerQualitySuiteLoader suite;
    private final AnswerQualityCaptureService captures;
    private final EvaluationCaptureMetadata metadata;
    private final ObjectMapper json;
    private final ApplicationContext context;
    private final String outputPath;
    private final Path suitePath;
    private final Path signoffPath;
    private final Path corpusManifestPath;
    private final boolean execute;
    private final String approvalFingerprint;

    @SuppressFBWarnings(value = "EI_EXPOSE_REP2", justification = "The shared Spring ObjectMapper is private and never exposed")
    public AnswerQualityCaptureRunner(
            AnswerQualitySuiteLoader suite,
            AnswerQualityCaptureService captures,
            EvaluationCaptureMetadata metadata,
            ObjectMapper json,
            ApplicationContext context,
            AnswerQualityCaptureOptions options) {
        this.suite = suite;
        this.captures = captures;
        this.metadata = metadata;
        this.json = json;
        this.context = context;
        this.outputPath = options.outputPath();
        this.suitePath = options.suitePath();
        this.signoffPath = options.signoffPath();
        this.corpusManifestPath = options.corpusManifestPath();
        this.execute = options.execute();
        this.approvalFingerprint = options.approvalFingerprint();
        if (metadata.ingestionWorkerEnabled() || metadata.seedEnabled()) {
            throw new IllegalStateException(
                    "Disable ingestion workers and seed ingestion for local answer capture");
        }
    }

    /** Dry-runs by default; live generation needs a matching suite/config approval fingerprint. */
    @Override
    public void run(ApplicationArguments arguments) {
        try {
            requireLoopbackEphemeralServer();
            List<AnswerQualityScenario> draft = loadForReview();
            List<AnswerQualityScenario> approved = loadApproved();
            String fingerprint = fingerprint(draft);
            if (!printDryRun(draft, approved.size(), fingerprint)) {
                captureApproved(approved, fingerprint);
            }
        } finally {
            if (context instanceof ConfigurableApplicationContext configurable) {
                configurable.close();
            }
        }
    }

    private void requireLoopbackEphemeralServer() {
        boolean localOnly = context instanceof ServletWebServerApplicationContext
                && "127.0.0.1".equals(context.getEnvironment().getProperty("server.address"))
                && Integer.valueOf(0).equals(context.getEnvironment().getProperty("server.port", Integer.class));
        if (!localOnly) {
            throw new IllegalStateException(
                    "Answer capture must bind only to 127.0.0.1 on an ephemeral server.port=0");
        }
    }

    private boolean printDryRun(List<AnswerQualityScenario> draft, int approvedCount, String fingerprint) {
        if (execute) {
            return false;
        }
        System.out.printf("Answer capture dry run: cases=%d approved=%d approvalFingerprint=%s%n",
                draft.size(), approvedCount, fingerprint);
        return true;
    }

    private void captureApproved(List<AnswerQualityScenario> approved, String fingerprint) {
        if (approvalFingerprint.isBlank() || !approvalFingerprint.equals(fingerprint)) {
            throw new IllegalStateException("Real answer capture requires the matching user-approved fingerprint: "
                    + fingerprint);
        }
        if (outputPath.isBlank()) {
            throw new IllegalStateException("Set app.evaluation.answer-capture.output outside the repository");
        }
        ensureOutsideRepository(Path.of(outputPath));
        List<RagTurnCapture> rows = approved.stream()
                .map(captures::capture)
                .map(row -> row.withRetrievalConfiguration(metadata.retrievalConfiguration())).toList();
        writePrivate(Path.of(outputPath), rows);
        System.out.printf("Captured %d approved answer-quality turns to %s%n", rows.size(), outputPath);
    }

    private String fingerprint(List<AnswerQualityScenario> scenarios) {
        Map<String, Object> plan = new LinkedHashMap<>();
        plan.put("backend", "java");
        plan.put("datasetSha256", suiteSha256());
        plan.put("signoffSha256", signoffSha256());
        if (suitePath != null && signoffPath != null && corpusManifestPath != null) {
            String corpusHash = suite.corpusManifestSha256(signoffPath, corpusManifestPath);
            if (!corpusHash.isBlank()) {
                plan.put("corpusManifestPath", corpusManifestPath.toString());
                plan.put("corpusManifestSha256", corpusHash);
            }
        }
        plan.put("datasetVersion", scenarios.getFirst().schemaVersion());
        plan.put("caseIds", scenarios.stream().map(AnswerQualityScenario::draftId).toList());
        plan.put("retrievalConfiguration", metadata.retrievalConfiguration());
        plan.put("outputPath", outputPath);
        plan.put("answerModel", metadata.answerModel());
        try {
            byte[] canonical = json.writeValueAsBytes(plan);
            return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(canonical));
        } catch (JacksonException | NoSuchAlgorithmException exception) {
            throw new IllegalStateException("Unable to fingerprint answer capture plan", exception);
        }
    }

    private List<AnswerQualityScenario> loadForReview() {
        return suitePath == null ? suite.loadForReview() : suite.loadForReview(suitePath);
    }

    private List<AnswerQualityScenario> loadApproved() {
        if (suitePath == null) {
            return suite.loadApproved();
        }
        return suite.loadApproved(suitePath, signoffPath, corpusManifestPath);
    }

    private String suiteSha256() {
        return suitePath == null ? suite.sha256() : suite.sha256(suitePath);
    }

    private String signoffSha256() {
        return signoffPath == null ? suite.signoffSha256() : suite.signoffSha256(signoffPath);
    }

    private static void ensureOutsideRepository(Path output) {
        Path current = Path.of(System.getProperty("user.dir")).toAbsolutePath().normalize();
        Path repositoryRoot = current;
        while (repositoryRoot != null && !Files.exists(repositoryRoot.resolve(".git"))) {
            repositoryRoot = repositoryRoot.getParent();
        }
        Path protectedRoot = repositoryRoot == null ? current : repositoryRoot;
        if (output.toAbsolutePath().normalize().startsWith(protectedRoot)) {
            throw new IllegalArgumentException("Answer capture artifacts must be written outside the repository");
        }
    }

    private void writePrivate(Path target, List<RagTurnCapture> rows) {
        Path parent = target.toAbsolutePath().getParent();
        if (parent == null) {
            throw new IllegalArgumentException("Answer capture output must have a parent directory");
        }
        try {
            Files.createDirectories(parent, PosixFilePermissions.asFileAttribute(
                    PosixFilePermissions.fromString("rwx------")));
            Files.setPosixFilePermissions(parent, PosixFilePermissions.fromString("rwx------"));
            Files.createFile(target, PosixFilePermissions.asFileAttribute(
                    PosixFilePermissions.fromString("rw-------")));
            try (BufferedWriter writer = Files.newBufferedWriter(target, StandardCharsets.UTF_8,
                    java.nio.file.StandardOpenOption.WRITE)) {
                for (RagTurnCapture row : rows) {
                    writer.write(json.writeValueAsString(row));
                    writer.newLine();
                }
            }
        } catch (IOException | UnsupportedOperationException | JacksonException exception) {
            throw new IllegalStateException("Unable to write private answer capture artifact", exception);
        }
    }
}
