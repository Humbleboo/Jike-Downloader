"""Per-range observations. Slots represent requests, not persistent TCP sockets."""
import heapq
import statistics
import time
from collections import deque


class Lane:
    def __init__(self,slot,start,end,attempt):
        self.slot,self.start,self.end,self.attempt=slot,start,end,attempt
        self.birth=self.last=time.monotonic()
        self.count=0
        self.samples=deque([(self.birth,0)])
        self.expired=False

    def receive(self,count):
        self.count+=count
        self.last=time.monotonic()

    def measure(self,now):
        if now-self.samples[-1][0]>=.45:
            self.samples.append((now,self.count))
        while len(self.samples)>1 and self.samples[1][0]<=now-4:
            self.samples.popleft()
        t,base=self.samples[0]
        return (self.count-base)/max(.25,now-t)


class LaneMonitor:
    normal_timeout=12
    tail_timeout=6

    def __init__(self,cap):
        self.free=list(range(cap))
        self.lanes={}
        self.rescues=0
        self.last_check=-float('inf')
        self.last_rescue=-float('inf')
        self.tail=False

    def assign(self,start,end,attempt):
        lane=Lane(heapq.heappop(self.free),start,end,attempt)
        self.lanes[lane.slot]=lane
        return lane

    def release(self,lane):
        del self.lanes[lane.slot]
        heapq.heappush(self.free,lane.slot)

    def inspect(self,active,tail,now):
        self.tail=tail
        if now-self.last_check<.5:
            return
        self.last_check=now
        for lane in self.lanes.values():
            lane.measure(now)
        if now-self.last_rescue<2:
            return
        # Do not churn every connection during a route-wide outage.
        if not tail and not any(l.count and now-l.last<3 for l in self.lanes.values()):
            return
        for task,lane in active.items():
            if task.done() or lane.attempt or lane.expired:
                continue
            threshold=self.tail_timeout if tail else self.normal_timeout
            if not lane.count:
                threshold+=4
            if now-lane.last>=threshold and task.cancel():
                lane.expired=True
                self.rescues+=1
                self.last_rescue=now
                break

    def snapshot(self,now):
        rates={l.slot:l.measure(now) for l in self.lanes.values()}
        moving=[v for v in rates.values() if v>0]
        slow=statistics.median(moving)*.25 if len(moving)>=3 else 0
        rows=[]
        for l in self.lanes.values():
            idle=now-l.last
            rate=rates[l.slot]
            if l.expired or idle>=5:
                state='stalled'
            elif not l.count:
                state='waiting'
            elif now-l.birth>=4 and (rate<slow or idle>=3):
                state='slow'
            else:
                state='ok'
            rows.append(dict(slot=l.slot,start=l.start,size=l.end-l.start,received=l.count,
                             idle=round(idle,1),rate=round(rate),state=state,retry=l.attempt))
        return dict(lanes=rows,rescues=self.rescues,tail=self.tail)
