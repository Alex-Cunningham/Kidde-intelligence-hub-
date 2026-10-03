/* Additive, unpopulated V2 identity and comparison foundation. No production execution. */
SET NOCOUNT ON;
SET XACT_ABORT ON;
SET ANSI_NULLS ON;
SET ANSI_PADDING ON;
SET ANSI_WARNINGS ON;
SET ARITHABORT ON;
SET CONCAT_NULL_YIELDS_NULL ON;
SET QUOTED_IDENTIFIER ON;
SET NUMERIC_ROUNDABORT OFF;
BEGIN TRY
 BEGIN TRANSACTION;
 IF OBJECT_ID(N'dbo.product_skus',N'U') IS NULL OR OBJECT_ID(N'dbo.reviews',N'U') IS NULL OR OBJECT_ID(N'dbo.product_families',N'U') IS NULL
  THROW 50111, 'Migration 011 requires migrations 001-007.', 1;

 IF OBJECT_ID(N'dbo.product_models',N'U') IS NULL
 CREATE TABLE dbo.product_models (
  model_id BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_product_models PRIMARY KEY,
  brand_id INT NOT NULL REFERENCES dbo.brands(brand_id),
  category_id INT NOT NULL REFERENCES dbo.product_categories(category_id),
  model_key NVARCHAR(200) NOT NULL,
  model_number NVARCHAR(300) NULL,
  display_name NVARCHAR(500) NOT NULL,
  product_family_id INT NULL REFERENCES dbo.product_families(product_family_id),
  lifecycle_status VARCHAR(20) NOT NULL CONSTRAINT DF_product_models_lifecycle DEFAULT('unknown'),
  governance_status VARCHAR(20) NOT NULL CONSTRAINT DF_product_models_governance DEFAULT('candidate'),
  effective_from DATE NULL, effective_to DATE NULL,
  provenance_source_id INT NULL REFERENCES dbo.data_sources(source_id),
  provenance_url NVARCHAR(2048) NULL, governance_notes NVARCHAR(2000) NULL,
  reviewed_by NVARCHAR(200) NULL, reviewed_at DATETIME2(3) NULL,
  created_at DATETIME2(3) NOT NULL CONSTRAINT DF_product_models_created DEFAULT(SYSUTCDATETIME()),
  CONSTRAINT UQ_product_models_key UNIQUE(brand_id,category_id,model_key),
  CONSTRAINT CK_product_models_status CHECK(governance_status IN ('candidate','approved','rejected','retired')),
  CONSTRAINT CK_product_models_lifecycle CHECK(lifecycle_status IN ('current','legacy','discontinued','upcoming','unknown')),
  CONSTRAINT CK_product_models_period CHECK(effective_from IS NULL OR effective_to IS NULL OR effective_to>=effective_from),
  CONSTRAINT CK_product_models_approval CHECK(governance_status<>'approved' OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL AND provenance_url IS NOT NULL))
 );

 IF OBJECT_ID(N'dbo.product_model_sku_memberships',N'U') IS NULL
 CREATE TABLE dbo.product_model_sku_memberships (
  model_sku_membership_id BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_product_model_sku_memberships PRIMARY KEY,
  model_id BIGINT NOT NULL REFERENCES dbo.product_models(model_id),
  product_sku_id BIGINT NOT NULL REFERENCES dbo.product_skus(product_sku_id),
  mapping_status VARCHAR(20) NOT NULL CONSTRAINT DF_model_sku_mapping_status DEFAULT('candidate'),
  effective_from DATE NULL, effective_to DATE NULL,
  provenance_url NVARCHAR(2048) NULL, rationale NVARCHAR(2000) NULL,
  reviewed_by NVARCHAR(200) NULL, reviewed_at DATETIME2(3) NULL,
  CONSTRAINT UQ_model_sku_membership UNIQUE(model_id,product_sku_id),
  CONSTRAINT CK_model_sku_status CHECK(mapping_status IN ('candidate','approved','rejected','needs_review')),
  CONSTRAINT CK_model_sku_period CHECK(effective_from IS NULL OR effective_to IS NULL OR effective_to>=effective_from),
  CONSTRAINT CK_model_sku_approval CHECK(mapping_status<>'approved' OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL AND provenance_url IS NOT NULL))
 );

 IF OBJECT_ID(N'dbo.retailer_skus',N'U') IS NULL
 CREATE TABLE dbo.retailer_skus (
  retailer_sku_id BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_retailer_skus PRIMARY KEY,
  source_id INT NOT NULL REFERENCES dbo.data_sources(source_id),
  market_code VARCHAR(20) NOT NULL,
  retailer_sku NVARCHAR(300) NULL, retailer_item_id NVARCHAR(300) NULL,
  listing_id BIGINT NULL REFERENCES dbo.product_listings(listing_id),
  manufacturer_sku NVARCHAR(300) NULL, pack_configuration NVARCHAR(500) NULL,
  lifecycle_status VARCHAR(20) NOT NULL CONSTRAINT DF_retailer_skus_lifecycle DEFAULT('unknown'),
  governance_status VARCHAR(20) NOT NULL CONSTRAINT DF_retailer_skus_status DEFAULT('candidate'),
  valid_from DATE NULL, valid_to DATE NULL,
  provenance_url NVARCHAR(2048) NULL, reviewed_by NVARCHAR(200) NULL, reviewed_at DATETIME2(3) NULL,
  CONSTRAINT CK_retailer_skus_identity CHECK(retailer_sku IS NOT NULL OR retailer_item_id IS NOT NULL),
  CONSTRAINT CK_retailer_skus_status CHECK(governance_status IN ('candidate','approved','rejected','retired')),
  CONSTRAINT CK_retailer_skus_period CHECK(valid_from IS NULL OR valid_to IS NULL OR valid_to>=valid_from),
  CONSTRAINT CK_retailer_skus_approval CHECK(governance_status<>'approved' OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL AND provenance_url IS NOT NULL))
 );

 IF OBJECT_ID(N'dbo.retailer_sku_model_mappings',N'U') IS NULL
 CREATE TABLE dbo.retailer_sku_model_mappings (
  retailer_sku_model_mapping_id BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_retailer_sku_model_mappings PRIMARY KEY,
  retailer_sku_id BIGINT NOT NULL REFERENCES dbo.retailer_skus(retailer_sku_id),
  model_id BIGINT NOT NULL REFERENCES dbo.product_models(model_id),
  product_sku_id BIGINT NULL REFERENCES dbo.product_skus(product_sku_id),
  mapping_status VARCHAR(20) NOT NULL CONSTRAINT DF_retailer_model_status DEFAULT('candidate'),
  valid_from DATE NULL, valid_to DATE NULL,
  provenance_url NVARCHAR(2048) NULL, rationale NVARCHAR(2000) NULL,
  reviewed_by NVARCHAR(200) NULL, reviewed_at DATETIME2(3) NULL,
  CONSTRAINT UQ_retailer_model_mapping UNIQUE(retailer_sku_id,model_id),
  CONSTRAINT CK_retailer_model_status CHECK(mapping_status IN ('candidate','approved','rejected','needs_review')),
  CONSTRAINT CK_retailer_model_period CHECK(valid_from IS NULL OR valid_to IS NULL OR valid_to>=valid_from),
  CONSTRAINT CK_retailer_model_approval CHECK(mapping_status<>'approved' OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL AND provenance_url IS NOT NULL))
 );

 IF OBJECT_ID(N'dbo.product_generations',N'U') IS NULL
 CREATE TABLE dbo.product_generations (
  generation_id BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_product_generations PRIMARY KEY,
  brand_id INT NOT NULL REFERENCES dbo.brands(brand_id),
  category_id INT NOT NULL REFERENCES dbo.product_categories(category_id),
  product_family_id INT NULL REFERENCES dbo.product_families(product_family_id),
  generation_key NVARCHAR(200) NOT NULL, generation_name NVARCHAR(300) NOT NULL,
  generation_ordinal INT NULL, generation_status VARCHAR(20) NOT NULL CONSTRAINT DF_generation_status DEFAULT('unknown'),
  governance_status VARCHAR(20) NOT NULL CONSTRAINT DF_generation_governance DEFAULT('candidate'),
  effective_from DATE NULL, effective_to DATE NULL,
  provenance_url NVARCHAR(2048) NULL, reviewed_by NVARCHAR(200) NULL, reviewed_at DATETIME2(3) NULL,
  CONSTRAINT UQ_product_generations_key UNIQUE(brand_id,category_id,generation_key),
  CONSTRAINT CK_generation_status CHECK(generation_status IN ('current','previous','legacy','upcoming','unknown')),
  CONSTRAINT CK_generation_governance CHECK(governance_status IN ('candidate','approved','rejected','retired')),
  CONSTRAINT CK_generation_period CHECK(effective_from IS NULL OR effective_to IS NULL OR effective_to>=effective_from),
  CONSTRAINT CK_generation_approval CHECK(governance_status<>'approved' OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL AND provenance_url IS NOT NULL))
 );

 IF OBJECT_ID(N'dbo.product_generation_memberships',N'U') IS NULL
 CREATE TABLE dbo.product_generation_memberships (
  generation_membership_id BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_generation_memberships PRIMARY KEY,
  model_id BIGINT NOT NULL REFERENCES dbo.product_models(model_id),
  generation_id BIGINT NOT NULL REFERENCES dbo.product_generations(generation_id),
  mapping_status VARCHAR(20) NOT NULL CONSTRAINT DF_generation_membership_status DEFAULT('candidate'),
  effective_from DATE NULL, effective_to DATE NULL,
  provenance_url NVARCHAR(2048) NULL, reviewed_by NVARCHAR(200) NULL, reviewed_at DATETIME2(3) NULL,
  CONSTRAINT UQ_generation_membership UNIQUE(model_id,generation_id),
  CONSTRAINT CK_generation_membership_status CHECK(mapping_status IN ('candidate','approved','rejected','needs_review')),
  CONSTRAINT CK_generation_membership_period CHECK(effective_from IS NULL OR effective_to IS NULL OR effective_to>=effective_from),
  CONSTRAINT CK_generation_membership_approval CHECK(mapping_status<>'approved' OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL AND provenance_url IS NOT NULL))
 );

 IF OBJECT_ID(N'dbo.product_model_relationships',N'U') IS NULL
 CREATE TABLE dbo.product_model_relationships (
  model_relationship_id BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_model_relationships PRIMARY KEY,
  source_model_id BIGINT NOT NULL REFERENCES dbo.product_models(model_id),
  target_model_id BIGINT NOT NULL REFERENCES dbo.product_models(model_id),
  relationship_type VARCHAR(40) NOT NULL,
  governance_status VARCHAR(20) NOT NULL CONSTRAINT DF_model_relationship_status DEFAULT('candidate'),
  confidence_score DECIMAL(5,4) NULL, effective_from DATE NULL, effective_to DATE NULL,
  provenance_url NVARCHAR(2048) NULL, rationale NVARCHAR(2000) NULL,
  reviewed_by NVARCHAR(200) NULL, reviewed_at DATETIME2(3) NULL,
  CONSTRAINT UQ_model_relationship UNIQUE(source_model_id,target_model_id,relationship_type),
  CONSTRAINT CK_model_relationship_distinct CHECK(source_model_id<>target_model_id),
  CONSTRAINT CK_model_relationship_type CHECK(relationship_type IN ('predecessor','successor','competitive_comparable','same_family','variant')),
  CONSTRAINT CK_model_relationship_status CHECK(governance_status IN ('candidate','approved','rejected','retired')),
  CONSTRAINT CK_model_relationship_confidence CHECK(confidence_score IS NULL OR confidence_score BETWEEN 0 AND 1),
  CONSTRAINT CK_model_relationship_period CHECK(effective_from IS NULL OR effective_to IS NULL OR effective_to>=effective_from),
  CONSTRAINT CK_model_relationship_approval CHECK(governance_status<>'approved' OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL AND provenance_url IS NOT NULL))
 );

 IF OBJECT_ID(N'dbo.comparable_product_groups',N'U') IS NULL
 CREATE TABLE dbo.comparable_product_groups (
  comparable_group_id BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_comparable_groups PRIMARY KEY,
  group_key NVARCHAR(200) NOT NULL CONSTRAINT UQ_comparable_group_key UNIQUE,
  group_name NVARCHAR(300) NOT NULL,
  category_id INT NOT NULL REFERENCES dbo.product_categories(category_id),
  feature_tier NVARCHAR(100) NULL, power_type NVARCHAR(100) NULL, sensor_technology NVARCHAR(100) NULL,
  pack_configuration NVARCHAR(100) NULL, generation_class NVARCHAR(100) NULL,
  market_code VARCHAR(20) NULL, source_id INT NULL REFERENCES dbo.data_sources(source_id),
  governance_status VARCHAR(20) NOT NULL CONSTRAINT DF_comparable_group_status DEFAULT('draft'),
  effective_from DATE NULL, effective_to DATE NULL,
  provenance_url NVARCHAR(2048) NULL, rationale NVARCHAR(2000) NULL,
  reviewed_by NVARCHAR(200) NULL, reviewed_at DATETIME2(3) NULL,
  CONSTRAINT CK_comparable_group_status CHECK(governance_status IN ('draft','approved','retired')),
  CONSTRAINT CK_comparable_group_period CHECK(effective_from IS NULL OR effective_to IS NULL OR effective_to>=effective_from),
  CONSTRAINT CK_comparable_group_approval CHECK(governance_status<>'approved' OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL AND provenance_url IS NOT NULL))
 );

 IF OBJECT_ID(N'dbo.comparable_group_models',N'U') IS NULL
 CREATE TABLE dbo.comparable_group_models (
  comparable_group_model_id BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_comparable_group_models PRIMARY KEY,
  comparable_group_id BIGINT NOT NULL REFERENCES dbo.comparable_product_groups(comparable_group_id),
  model_id BIGINT NOT NULL REFERENCES dbo.product_models(model_id),
  membership_status VARCHAR(20) NOT NULL CONSTRAINT DF_comparable_member_status DEFAULT('candidate'),
  rationale NVARCHAR(2000) NULL, provenance_url NVARCHAR(2048) NULL,
  reviewed_by NVARCHAR(200) NULL, reviewed_at DATETIME2(3) NULL,
  CONSTRAINT UQ_comparable_group_model UNIQUE(comparable_group_id,model_id),
  CONSTRAINT CK_comparable_member_status CHECK(membership_status IN ('candidate','approved','rejected')),
  CONSTRAINT CK_comparable_member_approval CHECK(membership_status<>'approved' OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL AND provenance_url IS NOT NULL))
 );

 IF OBJECT_ID(N'dbo.review_origins',N'U') IS NULL
 CREATE TABLE dbo.review_origins (
  review_origin_id BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_review_origins PRIMARY KEY,
  provider_name NVARCHAR(200) NOT NULL, origin_source NVARCHAR(300) NOT NULL,
  origin_review_id NVARCHAR(500) NOT NULL,
  origin_review_id_hash AS CONVERT(BINARY(32),HASHBYTES('SHA2_256',origin_review_id)) PERSISTED,
  governance_status VARCHAR(20) NOT NULL CONSTRAINT DF_review_origin_status DEFAULT('candidate'),
  provenance_url NVARCHAR(2048) NULL, reviewed_by NVARCHAR(200) NULL, reviewed_at DATETIME2(3) NULL,
  CONSTRAINT CK_review_origin_status CHECK(governance_status IN ('candidate','approved','rejected')),
  CONSTRAINT CK_review_origin_approval CHECK(governance_status<>'approved' OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL AND provenance_url IS NOT NULL))
 );
 IF OBJECT_ID(N'dbo.review_origin_observations',N'U') IS NULL
 CREATE TABLE dbo.review_origin_observations (
  review_origin_observation_id BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_review_origin_observations PRIMARY KEY,
  review_origin_id BIGINT NOT NULL REFERENCES dbo.review_origins(review_origin_id),
  review_id BIGINT NOT NULL REFERENCES dbo.reviews(review_id),
  display_source_id INT NOT NULL REFERENCES dbo.data_sources(source_id),
  display_listing_id BIGINT NULL REFERENCES dbo.product_listings(listing_id),
  mapping_status VARCHAR(20) NOT NULL CONSTRAINT DF_review_origin_observation_status DEFAULT('candidate'),
  provenance_url NVARCHAR(2048) NULL, reviewed_by NVARCHAR(200) NULL, reviewed_at DATETIME2(3) NULL,
  CONSTRAINT UQ_review_origin_observation UNIQUE(review_origin_id,review_id,display_source_id),
  CONSTRAINT CK_review_origin_observation_status CHECK(mapping_status IN ('candidate','approved','rejected','needs_review')),
  CONSTRAINT CK_review_origin_observation_approval CHECK(mapping_status<>'approved' OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL AND provenance_url IS NOT NULL))
 );

 IF OBJECT_ID(N'dbo.review_retailer_attributions',N'U') IS NULL
 CREATE TABLE dbo.review_retailer_attributions (
  review_retailer_attribution_id BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_review_retailer_attributions PRIMARY KEY,
  review_id BIGINT NOT NULL REFERENCES dbo.reviews(review_id),
  retailer_source_id INT NOT NULL REFERENCES dbo.data_sources(source_id),
  market_code VARCHAR(20) NOT NULL,
  mapping_status VARCHAR(20) NOT NULL CONSTRAINT DF_review_retailer_status DEFAULT('candidate'),
  provenance_url NVARCHAR(2048) NULL, rationale NVARCHAR(2000) NULL,
  reviewed_by NVARCHAR(200) NULL, reviewed_at DATETIME2(3) NULL,
  CONSTRAINT UQ_review_retailer_candidate UNIQUE(review_id,retailer_source_id,market_code),
  CONSTRAINT CK_review_retailer_status CHECK(mapping_status IN ('candidate','approved','rejected','needs_review')),
  CONSTRAINT CK_review_retailer_approval CHECK(mapping_status<>'approved' OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL AND provenance_url IS NOT NULL))
 );

 IF NOT EXISTS(SELECT 1 FROM sys.indexes WHERE object_id=OBJECT_ID(N'dbo.product_model_sku_memberships') AND name=N'UX_model_sku_approved')
  EXEC sys.sp_executesql N'CREATE UNIQUE INDEX UX_model_sku_approved ON dbo.product_model_sku_memberships(product_sku_id) WHERE mapping_status=''approved'';';
 IF NOT EXISTS(SELECT 1 FROM sys.indexes WHERE object_id=OBJECT_ID(N'dbo.retailer_skus') AND name=N'UX_retailer_sku_scoped')
  EXEC sys.sp_executesql N'CREATE UNIQUE INDEX UX_retailer_sku_scoped ON dbo.retailer_skus(source_id,market_code,retailer_sku) WHERE retailer_sku IS NOT NULL;';
 IF NOT EXISTS(SELECT 1 FROM sys.indexes WHERE object_id=OBJECT_ID(N'dbo.retailer_skus') AND name=N'UX_retailer_item_scoped')
  EXEC sys.sp_executesql N'CREATE UNIQUE INDEX UX_retailer_item_scoped ON dbo.retailer_skus(source_id,market_code,retailer_item_id) WHERE retailer_item_id IS NOT NULL;';
 IF NOT EXISTS(SELECT 1 FROM sys.indexes WHERE object_id=OBJECT_ID(N'dbo.retailer_skus') AND name=N'IX_retailer_sku_listing')
  CREATE INDEX IX_retailer_sku_listing ON dbo.retailer_skus(listing_id,governance_status) INCLUDE(source_id,market_code);
 IF NOT EXISTS(SELECT 1 FROM sys.indexes WHERE object_id=OBJECT_ID(N'dbo.retailer_skus') AND name=N'UX_retailer_sku_approved_listing')
  EXEC sys.sp_executesql N'CREATE UNIQUE INDEX UX_retailer_sku_approved_listing ON dbo.retailer_skus(listing_id) WHERE listing_id IS NOT NULL AND governance_status=''approved'';';
 IF NOT EXISTS(SELECT 1 FROM sys.indexes WHERE object_id=OBJECT_ID(N'dbo.retailer_sku_model_mappings') AND name=N'UX_retailer_model_approved')
  EXEC sys.sp_executesql N'CREATE UNIQUE INDEX UX_retailer_model_approved ON dbo.retailer_sku_model_mappings(retailer_sku_id) WHERE mapping_status=''approved'';';
 IF NOT EXISTS(SELECT 1 FROM sys.indexes WHERE object_id=OBJECT_ID(N'dbo.product_generation_memberships') AND name=N'UX_model_generation_approved')
  EXEC sys.sp_executesql N'CREATE UNIQUE INDEX UX_model_generation_approved ON dbo.product_generation_memberships(model_id) WHERE mapping_status=''approved'';';
 IF NOT EXISTS(SELECT 1 FROM sys.indexes WHERE object_id=OBJECT_ID(N'dbo.comparable_group_models') AND name=N'IX_comparable_member_model')
  CREATE INDEX IX_comparable_member_model ON dbo.comparable_group_models(model_id,membership_status) INCLUDE(comparable_group_id);
 IF NOT EXISTS(SELECT 1 FROM sys.indexes WHERE object_id=OBJECT_ID(N'dbo.review_origin_observations') AND name=N'UX_review_origin_approved')
  EXEC sys.sp_executesql N'CREATE UNIQUE INDEX UX_review_origin_approved ON dbo.review_origin_observations(review_id) WHERE mapping_status=''approved'';';
 IF NOT EXISTS(SELECT 1 FROM sys.indexes WHERE object_id=OBJECT_ID(N'dbo.review_origins') AND name=N'UX_review_origin_identity')
  CREATE UNIQUE INDEX UX_review_origin_identity ON dbo.review_origins(provider_name,origin_source,origin_review_id_hash);
 IF NOT EXISTS(SELECT 1 FROM sys.indexes WHERE object_id=OBJECT_ID(N'dbo.review_retailer_attributions') AND name=N'UX_review_retailer_approved')
  EXEC sys.sp_executesql N'CREATE UNIQUE INDEX UX_review_retailer_approved ON dbo.review_retailer_attributions(review_id) WHERE mapping_status=''approved'';';
 IF NOT EXISTS(SELECT 1 FROM sys.indexes WHERE object_id=OBJECT_ID(N'dbo.reviews') AND name=N'IX_reviews_v2_posted_source_rating')
  CREATE INDEX IX_reviews_v2_posted_source_rating ON dbo.reviews(review_date,source_id,review_id) INCLUDE(star_rating,rating_scale,rating_evidence_type,listing_id) WHERE review_date IS NOT NULL;
 COMMIT TRANSACTION;
END TRY
BEGIN CATCH
 IF XACT_STATE()<>0 ROLLBACK TRANSACTION;
 THROW;
END CATCH;
