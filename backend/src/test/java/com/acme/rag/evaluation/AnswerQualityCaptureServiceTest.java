package com.acme.rag.evaluation;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

import com.acme.rag.citation.CitationAccessValidator;
import com.acme.rag.citation.AssembledContext;
import com.acme.rag.citation.CitationResponseBuilder;
import com.acme.rag.citation.CitationValidator;
import com.acme.rag.citation.ContextAssembler;
import com.acme.rag.citation.SourcePreview;
import com.acme.rag.citation.SourceRepository;
import com.acme.rag.generation.AnswerGenerator;
import com.acme.rag.generation.GeneratedAnswer;
import com.acme.rag.retrieval.HybridRetrievalService;
import com.acme.rag.retrieval.RankedChunk;
import com.acme.rag.retrieval.RetrievalResult;
import com.acme.rag.retrieval.QueryIntent;
import com.acme.rag.security.CurrentIdentity;
import java.util.List;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import org.junit.jupiter.api.Test;

class AnswerQualityCaptureServiceTest {
    private static final Set<String> ENGINEERING = Set.of("PUBLIC", "ENGINEERING");
    private static final String DOCUMENT_ID = "doc-engineering-rate-limit-configuration";
    private static final String CHUNK_ID = "chunk-rate-limit";
    private static final String SOURCE_TEXT = "The default limit is 1,000 requests per minute per workspace.";

    @Test
    void capturesOnlyPostGateContextAndReauthorizedCitations() {
        HybridRetrievalService retrieval = mock(HybridRetrievalService.class);
        DemoRoleResolver roles = mock(DemoRoleResolver.class);
        AnswerGenerator generator = mock(AnswerGenerator.class);
        SourceRepository sources = mock(SourceRepository.class);
        CurrentIdentity identity = mock(CurrentIdentity.class);
        when(roles.rolesFor("alice")).thenReturn(ENGINEERING);
        when(retrieval.retrieveForEvaluation("What is the limit?", ENGINEERING)).thenReturn(sufficientResult());
        when(generator.enabled()).thenReturn(true);
        when(generator.generateDetailed(eq("What is the limit?"), any(QueryIntent.class),
                any(AssembledContext.class))).thenReturn(new GeneratedAnswer("The limit is 1,000 [S1].", 17, 8));
        when(generator.providerName()).thenReturn("test");
        when(generator.modelId()).thenReturn("fixed-test-model");
        when(sources.findAuthorized(CHUNK_ID, DOCUMENT_ID, ENGINEERING)).thenReturn(Optional.of(
                new SourcePreview(CHUNK_ID, DOCUMENT_ID, "Enterprise API Policy", 2, "Rate Limits", SOURCE_TEXT)));

        AnswerQualityCaptureService service = service(retrieval, roles, generator, sources, identity);
        RagTurnCapture capture = service.capture(scenario());

        assertThat(capture.backend()).isEqualTo("java");
        assertThat(capture.datasetVersion()).isEqualTo("answer-quality-blind-v1");
        assertThat(capture.groundingStatus()).isEqualTo("CITATIONS_PRESENT");
        assertThat(capture.citations()).containsExactly("S1");
        assertThat(capture.answerPromptTokens()).isEqualTo(17);
        assertThat(capture.answerCompletionTokens()).isEqualTo(8);
        assertThat(capture.retrievalContext()).singleElement().satisfies(context -> {
            assertThat(context.sourceDocumentId()).isEqualTo(DOCUMENT_ID);
            assertThat(context.text()).contains(SOURCE_TEXT).startsWith("[S1]");
            assertThat(context.documentVersion()).isEqualTo(2);
        });
        assertThat(capture.promptContext()).contains(SOURCE_TEXT).contains("<untrusted_source>");
        verify(sources).findAuthorized(CHUNK_ID, DOCUMENT_ID, ENGINEERING);
        verifyNoInteractions(identity);
    }

    @Test
    void abstentionCaptureHasNoContextOrCitation() {
        HybridRetrievalService retrieval = mock(HybridRetrievalService.class);
        DemoRoleResolver roles = mock(DemoRoleResolver.class);
        AnswerGenerator generator = mock(AnswerGenerator.class);
        SourceRepository sources = mock(SourceRepository.class);
        CurrentIdentity identity = mock(CurrentIdentity.class);
        when(roles.rolesFor("alice")).thenReturn(ENGINEERING);
        when(retrieval.retrieveForEvaluation("What is the limit?", ENGINEERING)).thenReturn(
                new RetrievalResult(List.of(), 0, 0, 0, false, "NO_AUTHORIZED_CANDIDATES", 0, List.of()));
        when(generator.enabled()).thenReturn(true);
        when(generator.providerName()).thenReturn("test");
        when(generator.modelId()).thenReturn("fixed-test-model");

        RagTurnCapture capture = service(retrieval, roles, generator, sources, identity).capture(scenario());

        assertThat(capture.groundingStatus()).isEqualTo("INSUFFICIENT_EVIDENCE");
        assertThat(capture.actualOutput()).isEqualTo(
                "I could not find sufficiently relevant authorized evidence to answer that question.");
        assertThat(capture.promptContext()).isEmpty();
        assertThat(capture.retrievalContext()).isEmpty();
        assertThat(capture.citations()).isEmpty();
    }

    private static AnswerQualityCaptureService service(HybridRetrievalService retrieval, DemoRoleResolver roles,
                                                       AnswerGenerator generator, SourceRepository sources,
                                                       CurrentIdentity identity) {
        return new AnswerQualityCaptureService(retrieval, roles, new ContextAssembler(12_000), generator,
                new CitationResponseBuilder(new CitationValidator()),
                new CitationAccessValidator(sources, identity));
    }

    private static AnswerQualityScenario scenario() {
        return new AnswerQualityScenario("answer-quality-blind-v1", "answer-test", List.of("rag-001"),
                "FACT_LOOKUP", "en", "APPROVED", "alice", "What is the limit?", "ANSWER",
                "The default is 1,000 requests per minute per workspace.", List.of("1,000 per minute"),
                List.of(), List.of(DOCUMENT_ID));
    }

    private static RankedChunk chunk() {
        return new RankedChunk(CHUNK_ID, UUID.randomUUID(), DOCUMENT_ID, "Enterprise API Policy", 2,
                "Rate Limits", SOURCE_TEXT, 1.0, 0.9, 0.8, false);
    }

    private static RetrievalResult sufficientResult() {
        return new RetrievalResult(List.of(chunk()), 1, 1, 0, true, "LEXICAL_AND_RELEVANCE_MATCH", 1,
                List.of(chunk()));
    }
}
