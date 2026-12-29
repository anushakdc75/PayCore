"""Small HTTP smoke/load probe. Requires httpx; never points at production by default."""
import argparse, statistics, time
from concurrent.futures import ThreadPoolExecutor, as_completed
import httpx

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--url",default="http://127.0.0.1:8000/health")
    parser.add_argument("--requests",type=int,default=100)
    parser.add_argument("--concurrency",type=int,default=10)
    args=parser.parse_args()
    if args.requests<1 or args.concurrency<1: parser.error("counts must be positive")
    def hit(_):
        start=time.perf_counter()
        with httpx.Client(timeout=5) as client: response=client.get(args.url)
        return response.status_code,(time.perf_counter()-start)*1000
    results=[]
    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        futures=[pool.submit(hit,i) for i in range(args.requests)]
        for future in as_completed(futures): results.append(future.result())
    latencies=[x[1] for x in results]
    print({"requests":len(results),"success_2xx":sum(200<=x[0]<300 for x in results),
           "errors":sum(not 200<=x[0]<300 for x in results),
           "p50_ms":round(statistics.median(latencies),2),
           "p95_ms":round(sorted(latencies)[int(.95*(len(latencies)-1))],2),
           "max_ms":round(max(latencies),2)})
if __name__=="__main__": main()
