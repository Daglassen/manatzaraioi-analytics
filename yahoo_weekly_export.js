# script used in Manatzaraioi Weekly Export
  
(async () => {

    const leagueId = 48560;

    const links = [...document.querySelectorAll(
        'li[data-target*="/matchup?week="]'
    )]
        .map(el => new URL(el.dataset.target, location.origin))
        .filter(url =>
            url.pathname === `/nba/${leagueId}/matchup`
        );

    const urls = [...new Set(links.map(url => url.href))];

    if (urls.length !== 6) {
        throw new Error(
            `Expected 6 matchups, found ${urls.length}`
        );
    }

    const week = new URL(urls[0]).searchParams.get("week");

    const matchups = [];

    for (const url of urls) {

        if (new URL(url).searchParams.get("week") !== week) {
            throw new Error("Mixed matchup weeks detected");
        }

        const response = await fetch(url, {
            credentials: "same-origin"
        });

        if (!response.ok) {
            throw new Error(`HTTP ${response.status}: ${url}`);
        }

        const html = await response.text();

        const doc = new DOMParser().parseFromString(
            html, "text/html"
        );

        const table = doc.querySelector(
            "#matchup-wall-header table"
        );

        if (!table) {
            throw new Error(`Matchup table not found: ${url}`);
        }

        matchups.push({
            html: `<!DOCTYPE html>
<html>
<head>
<link rel="canonical" href="${url}">
</head>
<body>
<section id="matchup-wall-header">
${table.outerHTML}
</section>
</body>
</html>`
        });
    }

    window.weeklyExport = {
        format: "manatzaraioi-matchups-v1",
        matchups
    };

    const blob = new Blob(
        [JSON.stringify(window.weeklyExport)],
        { type: "application/json" }
    );

    const downloadUrl = URL.createObjectURL(blob);

    const a = document.createElement("a");
    a.href = downloadUrl;
    a.download = `manatzaraioi_week_${week}.json`;
    a.click();

    setTimeout(() => URL.revokeObjectURL(downloadUrl), 1000);

    console.log(
        `SUCCESS! Week ${week}: ${matchups.length} matchups exported!`
    );

})();



