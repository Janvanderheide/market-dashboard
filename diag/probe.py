import urllib.request, time
UA="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
urls=[
"https://cdn.cboe.com/api/global/delayed_quotes/charts/historical/_SPX.json",
"https://cdn.cboe.com/api/global/delayed_quotes/charts/historical/_VIX.json",
"https://cdn.cboe.com/api/global/delayed_quotes/charts/historical/SPCX.json",
"https://cdn.cboe.com/api/global/delayed_quotes/quotes/_SPX.json",
"https://cdn.cboe.com/api/global/delayed_quotes/quotes/SPCX.json",
"https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv",
"https://live.euronext.com/en/intraday_chart/getChartData/NL0000000107-XAMS/max",
"https://live.euronext.com/intraday_chart/getChartData/NL0000000107-XAMS/intraday",
"https://api.nasdaq.com/api/quote/SPCX/historical?assetclass=stocks&fromdate=2026-06-01&limit=500",
"https://api.kraken.com/0/public/OHLC?pair=XBTUSD&interval=1440",
"https://api.kraken.com/0/public/OHLC?pair=PAXGUSD&interval=1440",
"https://api.coingecko.com/api/v3/coins/bitcoin/market_chart?vs_currency=usd&days=365",
"https://freegoldapi.com/data/latest.csv",
"https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/2026/all?type=daily_treasury_yield_curve&field_tdr_date_value=2026",
"https://query1.finance.yahoo.com/v8/finance/chart/GC=F?range=5d&interval=1d",
]
for u in urls:
    t=time.time()
    try:
        r=urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":UA,"Accept":"*/*"}),timeout=20); b=r.read()
        print("OK  ",r.status,len(b),u); print("     ",b[:300].decode('utf-8','replace').replace('\n',' | '))
        print("     TAIL",b[-200:].decode('utf-8','replace').replace('\n',' | '))
    except Exception as e: print("FAIL",round(time.time()-t,1),u,e)
