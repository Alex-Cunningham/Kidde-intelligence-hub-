let
    Files = SharePoint.Files("https://truepointagency.sharepoint.com/sites/TruePointDocuments", [ApiVersion=15]),
    Matches = Table.SelectRows(Files, each Text.Replace([Folder Path], "%20", " ") = "https://truepointagency.sharepoint.com/sites/TruePointDocuments/Shared Documents/Client Files/Kidde/Reporting/Competitor Dashboard/automated-data/" and [Name] = "accepted-model-data.json"),
    Content = if Table.RowCount(Matches)=1 then Binary.Buffer(Matches{0}[Content]) else error "Exactly one accepted release source is required",
    Envelope = Json.Document(Content),
    Rows = if Envelope[schema_version]=1 and Value.Is(Envelope[rows],type list) and Envelope[expected_rows]>0 then Envelope[rows] else error "Invalid release envelope",
    Records = Table.FromRecords(Rows, null, MissingField.UseNull),
    TextFields = Table.TransformColumnTypes(Records,List.Transform(Table.ColumnNames(Records),each {_,type text})),
    Typed = Table.TransformColumnTypes(TextFields,{{"Rating",Int64.Type},{"Written",Int64.Type},{"SourceDate",type date},{"Chirping",Int64.Type},{"Falsealarms",Int64.Type},{"Support",Int64.Type},{"Easeofuse",Int64.Type},{"Setup",Int64.Type}},"en-US"),
    Counted = Table.AddColumn(Typed,"ObservationCount",each 1,Int64.Type),
    LowStar = Table.AddColumn(Counted,"LowStarCount",each if [Rating]<=2 then 1 else 0,Int64.Type),
    CountOK = Table.RowCount(LowStar)=Envelope[expected_rows],
    KeysOK = Table.RowCount(Table.Distinct(Table.SelectColumns(LowStar,{"ObservationKey"})))=Envelope[expected_rows],
    RatingsOK = Table.RowCount(Table.SelectRows(LowStar,each [Rating]=null or [Rating]<1 or [Rating]>5))=0,
    MetricsOK = List.Sum(LowStar[Rating])=Envelope[metrics][rating_sum] and Table.RowCount(Table.SelectRows(LowStar,each Date.Year([SourceDate])=2026))=Envelope[metrics][dated_2026],
    Checked = if CountOK and KeysOK and RatingsOK and MetricsOK then LowStar else error "Release population or KPI validation failed"
in
    Checked
