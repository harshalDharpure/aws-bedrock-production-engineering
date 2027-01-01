"""Explicit operator-only fixture provisioning; never exposed as an HTTP route."""
import argparse
from .app import create_app
from .common import principal

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--mode",choices=["demo","aws"],required=True)
    p.add_argument("--issuer",required=True)
    p.add_argument("--subject",required=True)
    p.add_argument("--id",required=True)
    p.add_argument("--check-in",required=True)
    p.add_argument("--check-out",required=True)
    p.add_argument("--available-until",required=True)
    p.add_argument("--nightly-inr",type=int,required=True)
    a=p.parse_args()
    app=create_app(a.mode)
    app.reservations.seed(principal(a.issuer,a.subject),a.id,a.check_in,a.check_out,a.available_until,a.nightly_inr)
    print("Synthetic reservation seeded.")

if __name__=="__main__": main()
