#!/usr/bin/env python3
"""Local operator provisioning; never creates a default account/password."""
import argparse,getpass,os
from pathlib import Path
from store import Store,Problem
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--db",required=True,type=Path)
    p.add_argument("--tenant",required=True)
    p.add_argument("--email",required=True)
    p.add_argument("--quota",type=int,default=5)
    p.add_argument("--panel-subject")
    a=p.parse_args()
    os.umask(0o077);a.db.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    password=getpass.getpass("New account password (min 12 chars): ")
    if password!=getpass.getpass("Confirm password: "):raise SystemExit("Passwords differ")
    try:t=Store(a.db).create_tenant(a.tenant,a.email,password,a.quota,a.panel_subject)
    except Problem as e:raise SystemExit(e.message)
    print("Created tenant:",t)
if __name__=="__main__":main()
