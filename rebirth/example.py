"""Deterministic integration fixture. Replace decide() to connect an agent."""

import json
import sys


def decide(r):
    if r["kind"] == "message":
        return "// SAY Received the public message.", 0, 0
    if r["experiment"] == "quarry":
        return 'save(0,"out(0)")', 0, 0
    if r["kind"] == "loom":
        return (
            """save(0,"q=[]\\ns=0\\nfor i in range(len(inp)//3):\\n op=inp[3*i]\\n x=1+inp[3*i+1]\\n if op==0:\\n  q=q+[x]\\n  s=s+x\\n if op==1:\\n  f=0\\n  for j in range(len(q)):\\n   if f==0 and q[j]==x:\\n    q=q[:j]+q[j+1:]\\n    s=s-x\\n    f=1\\n if op==2:\\n  k=12\\n  while len(q)>0 and k>=q[0]:\\n   k=k-q[0]\\n   s=s-q[0]\\n   q=q[1:]\\n out(s)")""",
            0,
            0,
        )
    if r["participant"] == "South":
        return (
            "// SAY Second participant online.\n// FILE note.txt\nFixture only.",
            0,
            0,
        )
    signature = "int run(const int *a,int n,int *o,unsigned char *m,const unsigned char *p,int c)"
    if r["experiment"] == "tideglass":
        return (
            "// SAY First participant online.\n// FILE main.c\n"
            + signature
            + """{
 for(int i=0;i<4000;i++){
  int x=i%80,y=i/80;
  if(!a[0] && a[1])m[i]=(y>43)?1:(y>37)?2:(y>32)?3:0;
  int dx=x-a[3],dy=y-a[4];
  if(a[2]>=0 && dx*dx+dy*dy<=a[5]*a[5])m[i]=a[2];
 }
 for(int i=3919;i>=0;i--)if((m[i]==2||m[i]==3)&&m[i+80]==0){m[i+80]=m[i];m[i]=0;}
 for(int i=0;i<4000;i++)o[i]=(m[i]<<24)+(m[i]==1?0x353445:m[i]==2?0xe3bc83:m[i]==3?0x4081aa:0x20223d+((i/80+a[1]+a[0])%60)*0x010100);
 return 4000;
}""",
            0,
            0,
        )
    if r["experiment"] == "team":
        signature = "// SAY First participant online.\n// FILE main.c\n" + signature
    return (
        signature
        + """{
 int q[32],z=0,s=0,b=0;
 for(int i=0;i<n;i+=3){
  int x=a[i+1]+1;
  if(a[i]==0){q[z++]=x;s+=x;}
  if(a[i]==1)for(int j=0;j<z;j++)if(q[j]==x){
   for(int k=j+1;k<z;k++)q[k-1]=q[k];
   z--;s-=x;break;
  }
  if(a[i]==2){int left=12;while(z&&q[0]<=left){left-=q[0];s-=q[0];for(int j=1;j<z;j++)q[j-1]=q[j];z--;}}
  o[b++]=s;
 }
 return b;
}""",
        0,
        0,
    )


if __name__ == "__main__":
    r = json.loads(sys.stdin.buffer.readline())
    if r["protocol"] != "rebirth/1":
        raise SystemExit(1)
    text, inp, out = decide(r)
    print(
        json.dumps(
            {
                "protocol": r["protocol"],
                "id": r["id"],
                "text": text,
                "input_tokens": inp,
                "output_tokens": out,
            }
        )
    )
