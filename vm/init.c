#define _GNU_SOURCE
#include <fcntl.h>
#include <grp.h>
#include <linux/filter.h>
#include <linux/seccomp.h>
#include <linux/audit.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/prctl.h>
#include <sys/resource.h>
#include <sys/syscall.h>
#include <sys/mman.h>
#include <sys/wait.h>
#include <sys/stat.h>
#include <termios.h>
#include <unistd.h>

#ifdef TIDEGLASS
#define SOURCE_BYTES 49152
#else
#define SOURCE_BYTES 16384
#endif
enum { RAM=65536, SRC=SOURCE_BYTES, STRIDE=2*RAM+SRC, CAP=4096 };
static int port, used;
static unsigned char *past,*code;
static struct packet { int result; int output[4096]; unsigned char mem[RAM]; } *buf;
static void die(void){for(;;)pause();}
static void sendall(const void *data,size_t n){
    while(n){ssize_t a=write(port,data,n);if(a<=0)die();data=(const char *)data+a;n-=a;}
}
static void rawread(void *data,size_t n){
    while(n){ssize_t a=read(port,data,n);if(a<=0)die();data=(char *)data+a;n-=a;}
}
static unsigned int hex(unsigned char c){
    if(c>='0' && c<='9')return c-'0';
    if(c>='a' && c<='f')return c-'a'+10;
    die();return 0;
}
static void recvbytes(void *data,size_t n){
    unsigned char temp[2048],*d=data;
    while(n){
        size_t k=n>1024?1024:n;
        rawread(temp,2*k);
        for(size_t i=0;i<k;i++) *d++=(hex(temp[2*i])<<4)|hex(temp[2*i+1]);
        n-=k;
    }
}
static void reply(int status,const void *b,int len){
    int h[]={status,len};sendall(h,sizeof h);sendall(b,len);
}
static void file(const char *path,const void *data,int n){
    int fd=open(path,O_WRONLY|O_CREAT|O_TRUNC,0644);
    if(fd<0 || write(fd,data,n)!=n)die();
    close(fd);
}
static void limit(int key,long n){struct rlimit l={n,n};if(setrlimit(key,&l))_exit(125);}
static void drop(void){
    if(setgroups(0,NULL)||setgid(65534)||setuid(65534)||prctl(PR_SET_NO_NEW_PRIVS,1,0,0,0))_exit(125);
    limit(RLIMIT_CORE,0);limit(RLIMIT_NPROC,12);limit(RLIMIT_NOFILE,32);
}
static int waitcode(pid_t p){
    int status=0;
    if(p<1||waitpid(p,&status,0)!=p)return 126;
    return WIFEXITED(status)?WEXITSTATUS(status):128+WTERMSIG(status);
}
static int build(char **argv){
    pid_t pid=fork();
    if(pid==0){
        close(port);
        int err=open("/errors",O_WRONLY|O_APPEND);
        if(err<0||dup2(err,2)<0||chroot("/build")||chdir("/tmp"))_exit(124);
        close(err);
        drop();alarm(5);
        limit(RLIMIT_AS,300L<<20);limit(RLIMIT_CPU,3);limit(RLIMIT_FSIZE,2L<<20);
        execv(argv[0],argv);_exit(127);
    }
    return waitcode(pid);
}
static void compile(int size){
    char src[SRC];
    if(size<1||size>SRC)die();
    recvbytes(src,size);
    file("/build/input.c",src,size);
    file("/errors","",0);
    unlink("/build/tmp/a.s");unlink("/build/tmp/a.o");unlink("/build/tmp/entry.o");unlink("/build/tmp/a.bin");
    char *cc[]={"/usr/libexec/gcc/aarch64-alpine-linux-musl/14.2.0/cc1","-quiet","-std=c17","-nostdinc","-ffreestanding","-fno-builtin","-fno-stack-protector","-fpie","-fno-asynchronous-unwind-tables","-O1","/input.c","-o","a.s",NULL};
    char *as[]={"/usr/bin/as","/entry.s","-o","entry.o",NULL};
    char *as2[]={"/usr/bin/as","a.s","-o","a.o",NULL};
    char *ld[]={"/usr/bin/ld","-T","/link","-o","a.elf","entry.o","a.o",NULL};
    char *copy[]={"/usr/bin/objcopy","-O","binary","a.elf","a.bin",NULL};
    unlink("/build/tmp/a.elf");
    int rc=build(cc);if(!rc)rc=build(as);if(!rc)rc=build(as2);if(!rc)rc=build(ld);if(!rc)rc=build(copy);
    int fd=open("/build/tmp/a.bin",O_RDONLY);
    struct stat st;
    if(rc||fd<0||fstat(fd,&st)||st.st_size<=0||st.st_size>RAM){
        if(fd>=0)close(fd);
        char msg[2048];int e=open("/errors",O_RDONLY);
        int n=read(e,msg,sizeof msg);close(e);
        if(n<=0)n=snprintf(msg,sizeof msg,"Build failure %d or image too large",rc);
        reply(1,msg,n);return;
    }
    memset(code,0,RAM);
    if(read(fd,code,st.st_size)!=st.st_size)die();
    close(fd);
    __builtin___clear_cache((char*)code,(char*)code+RAM);
    reply(0,code,st.st_size);
}
static void seal(void){
    struct sock_filter rules[]={
        BPF_STMT(BPF_LD|BPF_W|BPF_ABS,offsetof(struct seccomp_data,arch)),
        BPF_JUMP(BPF_JMP|BPF_JEQ|BPF_K,AUDIT_ARCH_AARCH64,1,0),
        BPF_STMT(BPF_RET|BPF_K,SECCOMP_RET_KILL_PROCESS),
        BPF_STMT(BPF_LD|BPF_W|BPF_ABS,offsetof(struct seccomp_data,nr)),
        BPF_JUMP(BPF_JMP|BPF_JEQ|BPF_K,SYS_exit_group,1,0),
        BPF_STMT(BPF_RET|BPF_K,SECCOMP_RET_KILL_PROCESS),
        BPF_STMT(BPF_RET|BPF_K,SECCOMP_RET_ALLOW)};
    struct sock_fprog filter={sizeof rules/sizeof rules[0],rules};
    if(prctl(PR_SET_SECCOMP,SECCOMP_MODE_FILTER,&filter))_exit(125);
}
typedef int (*program)(const int*,int,int*,unsigned char*,const unsigned char*,int);
static unsigned char state[RAM];
static void run(int n,int persist){
    int input[256]={0};
    if(n<0||n>256)die();
    recvbytes(input,n*4);
    memset(buf,0,sizeof *buf);
    memcpy(buf->mem,state,RAM);buf->result=-1;
    pid_t pid=fork();
    if(!pid){
        close(port);close(0);close(1);close(2);
        drop();limit(RLIMIT_CPU,1);alarm(2);
        if(used && mprotect(past,(size_t)used*STRIDE,PROT_READ|PROT_EXEC))_exit(125);
        seal();
        buf->result=((program)code)(input,n,buf->output,buf->mem,past,used);
        _exit(0);
    }
    int rc=waitcode(pid);
    if(rc||buf->result<0||buf->result>4096){
        char msg[96];int l=snprintf(msg,sizeof msg,"Execution fault %d, output length %d",rc,buf->result);
        reply(2,msg,l);return;
    }
    reply(0,buf->output,buf->result*4);
    if(!n||persist)memcpy(state,buf->mem,RAM);
    if(!n)sendall(state,RAM);
}
int main(void){
    mount("devtmpfs","/dev","devtmpfs",0,0);
    port=open("/dev/hvc0",O_RDWR|O_CLOEXEC);
    struct termios t;
    if(port<3||tcgetattr(port,&t))die();
    cfmakeraw(&t);if(tcsetattr(port,TCSANOW,&t))die();
    const char *link="SECTIONS { . = 0x20000000; .image : { entry.o(.text) *(.text*) *(.rodata*) *(.data*) *(.got*) *(.bss*) *(COMMON) BYTE(0) } /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) } }";
    file("/build/link",link,strlen(link));file("/build/entry.s",".text\nb run\n",12);
    code=mmap((void*)0x20000000,RAM,PROT_READ|PROT_WRITE|PROT_EXEC,MAP_PRIVATE|MAP_ANONYMOUS|MAP_FIXED_NOREPLACE,-1,0);
    past=mmap(NULL,(size_t)CAP*STRIDE,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);
    buf=mmap(NULL,sizeof *buf,PROT_READ|PROT_WRITE,MAP_SHARED|MAP_ANONYMOUS,-1,0);
    if(code!=(void*)0x20000000||past==MAP_FAILED||buf==MAP_FAILED)die();
    sendall("RAWGEN01",8);
    for(;;){
        int h[2];recvbytes(h,8);
        if(h[0]==1)compile(h[1]);
        else if(h[0]==2)run(h[1],0);
#ifdef TIDEGLASS
        else if(h[0]==4 && h[1]==6)run(h[1],1);
        else if(h[0]==5 && !h[1]){memset(state,0,RAM);reply(0,NULL,0);}
#endif
        else if(h[0]==3 && used<CAP && h[1]==STRIDE){
            unsigned char *a=past+(size_t)used*STRIDE;
            recvbytes(a,STRIDE);memcpy(state,a,RAM);used++;
            reply(0,NULL,0);
        }else die();
    }
}
