package com.acme.rag.evaluation;

import java.util.List;

/** Hash-bound case sign-off; this approval does not authorize answer capture or judge execution. */
public record AnswerQualitySuiteApproval(String schemaVersion, String suitePath, String suiteSha256,
                                         String approvedBy, String approvedAt, String approvalScope,
                                         List<String> approvedCaseIds, List<String> deferredCaseIds,
                                         boolean liveEvaluationApproved, String datasetVersion,
                                         String custodian, String reviewer, String corpusManifestSha256) {
    public AnswerQualitySuiteApproval {
        approvedCaseIds = List.copyOf(approvedCaseIds);
        deferredCaseIds = List.copyOf(deferredCaseIds);
    }
}
