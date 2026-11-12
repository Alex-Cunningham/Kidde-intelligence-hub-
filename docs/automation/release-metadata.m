// TEMPLATE: add a ReleaseMetadata query to the approved shared-workspace copy.
// pApprovedFolderUrl must be the SAME exact approved folder as Observations.
// This does not replace the existing report or change production SQL.
let
    Files = SharePoint.Files("https://truepointagency.sharepoint.com/sites/TruePointDocuments", [ApiVersion = 15]),
    Matches = Table.SelectRows(Files, each [Folder Path] = pApprovedFolderUrl and [Name] = "accepted-model-data.json"),
    Content = if Table.RowCount(Matches) = 1 then Matches{0}[Content] else error "Exactly one approved source file is required",
    Envelope = Json.Document(Content),
    Valid = Envelope[schema_version] = 1 and Value.Is(Envelope[release], type text) and Value.Is(Envelope[sha256], type text) and Text.Length(Envelope[sha256]) = 64,
    Metadata = if Valid then #table(type table [release = text, sha256 = text], {{Envelope[release], Envelope[sha256]}}) else error "Release metadata missing"
in
    Metadata
