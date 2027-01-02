"""Teltonika Codec 8 TCP implementation. Only opt-in restricted listener.
Protocol reference: https://wiki.teltonika-gps.com/view/Teltonika_Data_Sending_Protocols
No vendor source code reused. Codec 8E, UDP and device commands not implemented.
"""
import asyncio, argparse, hashlib, struct, time
from store import Store,Problem

class FrameError(ValueError):pass
def crc16(data):
    crc=0
    for byte in data:
        crc^=byte
        for _ in range(8):crc=(crc>>1)^0xA001 if crc&1 else crc>>1
    return crc

def decode_frame(frame):
    if len(frame)<15 or frame[:4]!=b"\0"*4:raise FrameError("Bad preamble")
    n=struct.unpack_from(">I",frame,4)[0]
    if n>8192 or n!=len(frame)-12:raise FrameError("Bad data length")
    payload=frame[8:-4]
    if struct.unpack(">I",frame[-4:])[0]!=crc16(payload):raise FrameError("Bad CRC")
    if payload[0]!=8:raise FrameError("Unsupported codec")
    count=payload[1]
    if not 1<=count<=100 or payload[-1]!=count:raise FrameError("Bad record count")
    end=len(payload)-1;pos=2;rows=[]
    def take(n):
        nonlocal pos
        if pos+n>end:raise FrameError("Truncated AVL record")
        data=payload[pos:pos+n];pos+=n;return data
    def num(n,signed=False):return int.from_bytes(take(n),"big",signed=signed)
    for _ in range(count):
        start=pos
        ts=num(8);priority=num(1);lon=num(4,True)/1e7;lat=num(4,True)/1e7
        altitude=num(2,True);heading=num(2);satellites=num(1);speed=num(2)
        event=num(1);total=num(1);observed=0
        for length in (1,2,4,8):
            k=num(1);observed+=k
            if observed>total:raise FrameError("Bad IO count")
            for _ in range(k):num(1);take(length)
        if observed!=total or not -90<=lat<=90 or not -180<=lon<=180 or not 0<=heading<360 or speed>1000 or not 946684800000<=ts<=int(time.time()*1000)+300000:raise FrameError("Invalid AVL record")
        rows.append(dict(event_id=hashlib.sha256(payload[start:pos]).hexdigest(),ts=ts,lat=lat,lon=lon,speed=speed,heading=heading,valid=satellites>0))
    if pos!=end:raise FrameError("Unexpected trailing data")
    return rows

async def receive(store,reader,writer):
    try:
        peer=writer.get_extra_info("peername")[0]
        n=int.from_bytes(await asyncio.wait_for(reader.readexactly(2),10),"big")
        if n!=15:raise FrameError("Invalid IMEI length")
        imei=(await asyncio.wait_for(reader.readexactly(n),10)).decode("ascii")
        d=await asyncio.to_thread(store.tcp_device,imei,peer) if imei.isdecimal() else None
        writer.write(b"\x01" if d else b"\x00");await writer.drain()
        if not d:return
        while True:
            head=await asyncio.wait_for(reader.readexactly(8),120)
            size=struct.unpack_from(">I",head,4)[0]
            if head[:4]!=b"\0"*4 or not 3<=size<=8192:raise FrameError("Invalid packet header")
            packet=head+await asyncio.wait_for(reader.readexactly(size+4),20)
            rows=decode_frame(packet)
            result=await asyncio.to_thread(store.ingest,d,rows,None,imei,peer)
            # ACK only after durable commit; duplicate frames also acknowledged.
            writer.write(struct.pack(">I",result["accepted"]));await writer.drain()
    except (asyncio.IncompleteReadError,asyncio.TimeoutError,UnicodeError,FrameError,Problem,OSError):pass
    finally:
        writer.close()
        try:await writer.wait_closed()
        except OSError:pass

async def serve(args):
    store=Store(args.db);sem=asyncio.Semaphore(64)
    async def handle(r,w):
        if sem.locked():
            w.close();return
        async with sem:await receive(store,r,w)
    server=await asyncio.start_server(handle,args.bind,args.port,limit=16384,backlog=64)
    async with server:await server.serve_forever()

def main():
    p=argparse.ArgumentParser();p.add_argument("--db",required=True);p.add_argument("--port",type=int,default=15027);p.add_argument("--bind",default="127.0.0.1")
    p.add_argument("--allow-private-network",action="store_true")
    a=p.parse_args()
    import ipaddress
    ip=ipaddress.ip_address(a.bind)
    if not ip.is_loopback and (not ip.is_private or ip.is_unspecified or ip.is_multicast or not a.allow_private_network):
        raise SystemExit("Only loopback or explicitly approved private bind is supported. Use a private APN/VPN; IMEI is not strong authentication.")
    asyncio.run(serve(a))
if __name__=="__main__":main()
