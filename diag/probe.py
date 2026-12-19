import urllib.request, time
UA="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
urls=[
"https://quote.cnbc.com/quote-html-webservice/restQuote/symbolType/symbol?symbols=.AEX|.SPX|SPCX|@GC.1|.VIX|BTC.CM=&requestMethod=itv&noform=0&partnerId=2&fund=1&exthrs=1&output=json",
"https://ts-api.cnbc.com/harmony/app/charts/5Y.json?symbol=.AEX",
"https://ts-api.cnbc.com/harmony/app/charts/1Y.json?symbol=SPCX",
"https://ts-api.cnbc.com/harmony/app/charts/5Y.json?symbol=.SPX",
"https://ts-api.cnbc.com/harmony/app/charts/5Y.json?symbol=@GC.1",
"https://api.onvista.de/api/v1/instruments/query?searchValue=AEX",
"https://www.boerse-frankfurt.de/",
]
for u in urls:
    t=time.time()
    try:
        r=urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":UA,"Accept":"*/*"}),timeout=20); b=r.read()
        print("OK  ",r.status,len(b),u); print("     ",b[:600].decode('utf-8','replace').replace('\n',' | '))
        print("     TAIL",b[-200:].decode('utf-8','replace').replace('\n',' | '))
    except Exception as e: print("FAIL",round(time.time()-t,1),u,e)
