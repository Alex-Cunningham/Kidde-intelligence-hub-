// TEMPLATE: configure pApprovedFolderUrl only after administrator approval.
// Replace only the Observations source on a rollback-protected model copy.
// Query/connector credentials and actual service refresh still need testing.
let
    Files = SharePoint.Files("https://truepointagency.sharepoint.com/sites/TruePointDocuments", [ApiVersion = 15]),
    Matches = Table.SelectRows(Files, each [Folder Path] = pApprovedFolderUrl and [Name] = "accepted-model-data.json"),
    Content = if Table.RowCount(Matches) = 1 then Matches{0}[Content] else error "Exactly one approved source file is required",
    Envelope = Json.Document(Content),
    Rows = if Envelope[schema_version] = 1 and Value.Is(Envelope[rows], type list) then Envelope[rows] else error "Release envelope schema mismatch",
    Source = Table.FromRecords(Rows, null, MissingField.UseNull),
    Required = {"ObservationKey", "Brand", "Retailer", "SourceListing", "ProductLabel", "SourceDate", "DateBasis", "Rating", "EvidenceSHA256"},
    Fields = if List.ContainsAll(Table.ColumnNames(Source), Required) then Source else error "Required column missing",
    OptionalText = if Table.HasColumns(Fields, "ReviewText") then Fields else Table.AddColumn(Fields, "ReviewText", each null, type nullable text),
    Typed = Table.TransformColumnTypes(OptionalText, {{"ObservationKey", type text}, {"Brand", type text}, {"Retailer", type text}, {"SourceListing", type text}, {"ProductLabel", type text}, {"SourceDate", type date}, {"DateBasis", type text}, {"Rating", Int64.Type}, {"ReviewText", type text}, {"EvidenceSHA256", type text}}, "en-US"),
    CountOK = Table.RowCount(Typed) = Envelope[expected_rows] and Table.RowCount(Typed) > 0,
    KeysOK = Table.RowCount(Table.Distinct(Table.SelectColumns(Typed, {"ObservationKey"}))) = Table.RowCount(Typed),
    RatingsOK = Table.RowCount(Table.SelectRows(Typed, each [Rating] = null or [Rating] < 1 or [Rating] > 5)) = 0,
    Checked = if CountOK and KeysOK and RatingsOK then Typed else error "Release row count, identity or rating validation failed"
in
    Checked
