param(
    [int]$StartYear = 1991,
    [int]$EndYear = 2020,
    [string]$OutputPath = '.\data\processed\access_cm2_baseline_1991_2020.csv'
)

if ($StartYear -gt $EndYear) {
    throw 'StartYear must be earlier than or equal to EndYear.'
}
$ErrorActionPreference = 'Stop'
$python = '.\.venv\Scripts\python.exe'
$nasaBase = 'https://ds.nccs.nasa.gov/thredds/ncss/grid/AMES/NEX/GDDP-CMIP6/ACCESS-CM2'

$baselineRows = foreach ($year in $StartYear..$EndYear) {
    $scenario = if ($year -le 2014) { 'historical' } else { 'ssp245' }
    $stem = "nasa_access_cm2_${scenario}_${year}"
    $daily = ".\data\raw\${stem}.csv"
    $fromNetcdf = ".\data\raw\${stem}_from_netcdf.csv"
    $monthly = ".\data\processed\${stem}_monthly.csv"

    if (Test-Path $fromNetcdf) {
        $daily = $fromNetcdf
    }

    if (-not (Test-Path $daily)) {
        $file = "tas_day_ACCESS-CM2_${scenario}_r1i1p1f1_gn_${year}_v2.0.nc"
        $url = "$nasaBase/$scenario/r1i1p1f1/tas/$file"
        $query = "?var=tas&latitude=18.52&longitude=73.86&time_start=${year}-01-01T00:00:00Z&time_end=${year}-12-31T23:59:59Z&accept=csv"

        Write-Host "Downloading $year ($scenario)"
        curl.exe --fail --location --retry 2 --max-time 120 `
            --output "$daily.part" ($url + $query)
        if ($LASTEXITCODE -ne 0) {
            throw "NASA download failed for $year ($scenario)."
        }
        Move-Item -LiteralPath "$daily.part" -Destination $daily
    }

    & $python .\aggregate_model_temperature.py $daily $monthly --year $year |
        Out-Host
    if ($LASTEXITCODE -ne 0) {
        throw "Monthly aggregation failed for $year ($scenario)."
    }

    foreach ($row in (Import-Csv $monthly)) {
        [pscustomobject]@{
            model_name    = 'ACCESS-CM2'
            scenario      = $scenario
            month_start   = $row.month_start
            temperature_c = $row.temperature_c
        }
    }
}

$expectedMonths = ($EndYear - $StartYear + 1) * 12
if ($baselineRows.Count -ne $expectedMonths) {
    throw "Expected $expectedMonths months. Found $($baselineRows.Count)."
}

$baselineRows | Export-Csv -Path $OutputPath -NoTypeInformation -Encoding ascii
Write-Host "Saved $($baselineRows.Count) months to $OutputPath"