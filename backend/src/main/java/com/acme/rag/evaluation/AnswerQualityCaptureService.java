package com.acme.rag.evaluation;

import com.acme.rag.citation.CitationAccessValidator;
import com.acme.rag.citation.CitationEvidence;
import com.acme.rag.citation.CitationResponseBuilder;
import com.acme.rag.citation.ContextAssembler;
import com.acme.rag.generation.AnswerGenerator;
import com.acme.rag.retrieval.HybridRetrievalService;
import java.util.List;
import java.util.Map;
import java.util.Set;
import org.springframework.stereotype.Service;

/** Captures the same deterministic, role-scoped chat path without exposing data through the public API. */
@Service
public final class AnswerQualityCaptureService {
    private static final String INSUFFICIENT = "I could not find sufficiently relevant authorized evidence to answer that question.";
    private static final String INVALID_CITATION = "Citations identify supplied sources only; no answer claim was validated.";
    private final HybridRetrievalService retrieval;
    private final DemoRoleResolver roles;
    private final ContextAssembler contexts;
    private final AnswerGenerator generator;
    private final CitationResponseBuilder citations;
    private final CitationAccessValidator citationAccess;

    public AnswerQualityCaptureService(HybridRetrievalService retrieval, DemoRoleResolver roles,
                                      ContextAssembler contexts, AnswerGenerator generator,
                                      CitationResponseBuilder citations, CitationAccessValidator citationAccess) {
        this.retrieval = retrieval;
        this.roles = roles;
        this.contexts = contexts;
        this.generator = generator;
        this.citations = citations;
        this.citationAccess = citationAccess;
    }

    /** Captures a turn with deterministic planning and no identity-supplied role overrides. */
    public RagTurnCapture capture(AnswerQualityScenario scenario) {
        if (!generator.enabled()) {
            throw new IllegalStateException("Answer generation must be enabled for answer-quality capture");
        }
        long started = System.nanoTime();
        Set<String> allowedRoles = roles.rolesFor(scenario.user());
        long retrievalStarted = System.nanoTime();
        var result = retrieval.retrieveForEvaluation(scenario.input(), allowedRoles);
        long retrievalNanos = System.nanoTime() - retrievalStarted;
        AnswerCapture answer = answer(scenario, result, allowedRoles);
        List<RagTurnCapture.CapturedContext> captured = answer.evidence().stream()
                .map(AnswerQualityCaptureService::captureContext).toList();
        return new RagTurnCapture("rag-turn-capture-v1", "java", scenario.draftId(), scenario.schemaVersion(),
                scenario.input(), answer.text(), answer.groundingStatus(), generator.providerName(), generator.modelId(),
                answer.promptTokens(), answer.completionTokens(), Map.of(), answer.promptContext(), captured,
                answer.citations().stream().map(citation -> citation.citationId()).toList(),
                toMillis(retrievalNanos), toMillis(answer.generationNanos()), toMillis(System.nanoTime() - started));
    }

    private AnswerCapture answer(AnswerQualityScenario scenario,
                                 com.acme.rag.retrieval.RetrievalResult result, Set<String> allowedRoles) {
        String answer = INSUFFICIENT;
        String groundingStatus = "INSUFFICIENT_EVIDENCE";
        String promptContext = "";
        List<CitationEvidence> evidence = List.of();
        List<com.acme.rag.citation.Citation> resolved = List.of();
        Integer promptTokens = null;
        Integer completionTokens = null;
        long generationNanos = 0;
        if (result.evidenceSufficient()) {
            var assembled = contexts.assemble(result.chunks());
            evidence = assembled.evidence();
            promptContext = assembled.promptContext();
            long generationStarted = System.nanoTime();
            com.acme.rag.generation.GeneratedAnswer generated;
            try {
                generated = generator.generateDetailed(scenario.input(), result.planningDiagnostics().intent(), assembled);
            } finally {
                generationNanos = System.nanoTime() - generationStarted;
            }
            promptTokens = generated.promptTokens();
            completionTokens = generated.completionTokens();
            String sanitized = citations.stripUnsupportedCitationClaims(generated.text(), evidence);
            var validated = citations.validate(sanitized, evidence);
            var authorized = citationAccess.reauthorize(validated, allowedRoles);
            if (authorized.citations().isEmpty()) {
                answer = INVALID_CITATION;
            } else {
                answer = authorized.answer();
                resolved = authorized.citations();
                groundingStatus = authorized.groundingStatus();
            }
        }
        return new AnswerCapture(answer, groundingStatus, promptContext, evidence, resolved,
                promptTokens, completionTokens, generationNanos);
    }

    private static RagTurnCapture.CapturedContext captureContext(CitationEvidence evidence) {
        var chunk = evidence.chunk();
        String text = chunk.text().replace("<", "\\u003c").replace(">", "\\u003e");
        String section = chunk.section() == null || chunk.section().isBlank() ? "" : " - " + chunk.section();
        String contextBlock = "[" + evidence.citationId() + "] " + chunk.title() + " (version " + chunk.version()
                + ")" + section + "\n<untrusted_source>\n" + text + "\n</untrusted_source>\n\n";
        return new RagTurnCapture.CapturedContext(evidence.citationId(), chunk.documentId(), chunk.version(),
                chunk.chunkId(), chunk.section(), contextBlock);
    }

    private static long toMillis(long nanos) {
        return java.util.concurrent.TimeUnit.NANOSECONDS.toMillis(nanos);
    }

    private record AnswerCapture(String text, String groundingStatus, String promptContext,
                                 List<CitationEvidence> evidence,
                                 List<com.acme.rag.citation.Citation> citations, Integer promptTokens,
                                 Integer completionTokens, long generationNanos) {
        private AnswerCapture {
            evidence = List.copyOf(evidence);
            citations = List.copyOf(citations);
        }
    }
}
