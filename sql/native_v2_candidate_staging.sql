/* Approval-gated isolated candidate staging. No canonical promotion or model assignment. */
IF OBJECT_ID(N'dbo.native_v2_candidate_batches',N'U') IS NULL
CREATE TABLE dbo.native_v2_candidate_batches (
 batch_sha256 CHAR(64) NOT NULL PRIMARY KEY,
 expected_count INT NOT NULL,
 status VARCHAR(32) NOT NULL CHECK(status IN ('quarantined','withdrawn')),
 created_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME()
);
IF OBJECT_ID(N'dbo.native_v2_review_candidates',N'U') IS NULL
CREATE TABLE dbo.native_v2_review_candidates (
 batch_sha256 CHAR(64) NOT NULL REFERENCES dbo.native_v2_candidate_batches(batch_sha256),
 review_key CHAR(64) NOT NULL,
 source_name VARCHAR(80) NOT NULL,
 destination_instance VARCHAR(80) NOT NULL,
 external_review_id NVARCHAR(500) NOT NULL,
 source_product_id NVARCHAR(500) NULL,
 rating TINYINT NOT NULL CHECK(rating BETWEEN 1 AND 5),
 ui_displayed_posted_date DATE NOT NULL,
 review_submission_date DATE NULL CHECK(review_submission_date IS NULL),
 model_id BIGINT NULL CHECK(model_id IS NULL),
 payload_json NVARCHAR(MAX) NOT NULL CHECK(ISJSON(payload_json)=1),
 PRIMARY KEY(batch_sha256,review_key),
 UNIQUE(batch_sha256,source_name,destination_instance,external_review_id)
);
