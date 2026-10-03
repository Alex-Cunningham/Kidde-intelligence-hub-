/* Logical rollback only, separately authorized. Retain evidence and identities for audit. */
SET XACT_ABORT ON;
DECLARE @batch CHAR(64)=NULL;
IF @batch IS NULL THROW 50117,'Bind the approved batch hash before withdrawal.',1;
BEGIN TRANSACTION;
UPDATE dbo.native_v2_candidate_batches SET status='withdrawn' WHERE batch_sha256=@batch AND status='quarantined';
IF @@ROWCOUNT<>1 BEGIN ROLLBACK TRANSACTION; THROW 50118,'Expected one candidate batch.',1; END;
COMMIT TRANSACTION;
/* No canonical reviews, mappings, 011 identity tables, or existing serving views are removed. */
