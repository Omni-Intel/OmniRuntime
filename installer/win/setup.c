/* x64-only, user context. No shell, PATH search, registry changes or system install. */
#include <stddef.h>
typedef unsigned char BYTE;
typedef unsigned int DWORD;
typedef unsigned long long U;
typedef long long L;
typedef void *H;
typedef wchar_t W;
typedef const W *S;
typedef struct{DWORD a;unsigned short b,c;BYTE d[8];} Guid;
typedef struct{S name;DWORD size;BYTE hash[32];int pe;} Pin;
#include "build/pins.h"
typedef struct { DWORD attrs,times[6],sizeHi,sizeLo,r1,r2; W name[260],alt[14]; } Find;
typedef struct{DWORD size;S file;H h;H subject;} TrustFile;
typedef struct{DWORD size;H cb,client;DWORD ui,rev,choice;TrustFile *file;DWORD action;H state;S url;DWORD flags,context;H settings;} Trust;
typedef struct{H process,thread;DWORD pid,tid;} Proc;
typedef struct{DWORD size;W *reserved,*desk,*title;DWORD fields[8];unsigned short show,pad;H data,in,out,err;} Startup;
typedef struct{DWORD style;L(*fn)(H,DWORD,U,L);int cls,win;H inst,icon,cursor,bg;S menu,name;} Class;
_Static_assert(sizeof(Find)==592&&sizeof(Startup)==104&&sizeof(Trust)==88&&sizeof(Class)==72,"x64 ABI");
#define F(t,n,p) __declspec(dllimport) t n p
F(int,SetEnvironmentVariableW,(S,S)); F(H,GetModuleHandleW,(S)); F(int,CloseHandle,(H)); F(int,SetDefaultDllDirectories,(DWORD)); F(DWORD,GetLastError,(void));
F(int,SHGetKnownFolderPath,(const Guid*,DWORD,H,W**)); F(void,CoTaskMemFree,(H));
F(DWORD,GetModuleFileNameW,(H,W*,DWORD)); F(DWORD,GetSystemDirectoryW,(W*,DWORD));
F(int,CreateDirectoryW,(S,H)); F(int,RemoveDirectoryW,(S)); F(int,DeleteFileW,(S));
F(DWORD,GetFileAttributesW,(S)); F(H,FindFirstFileW,(S,Find*)); F(int,FindNextFileW,(H,Find*)); F(int,FindClose,(H));
F(H,CreateFileW,(S,DWORD,DWORD,H,DWORD,DWORD,H)); F(int,ReadFile,(H,H,DWORD,DWORD*,H)); F(int,WriteFile,(H,H,DWORD,DWORD*,H));
F(int,GetFileSizeEx,(H,L*)); F(int,FlushFileBuffers,(H));
F(int,CreateProcessW,(S,W*,H,H,int,DWORD,H,S,Startup*,Proc*)); F(DWORD,WaitForSingleObject,(H,DWORD)); F(int,GetExitCodeProcess,(H,DWORD*));
typedef struct {DWORD size;H descriptor;int inherit;} Security;
F(int,CreatePipe,(H*,H*,Security*,DWORD));
F(int,SetHandleInformation,(H,DWORD,DWORD));
F(int,PeekNamedPipe,(H,H,DWORD,DWORD*,DWORD*,DWORD*));
F(int,MultiByteToWideChar,(DWORD,DWORD,const char*,int,W*,int));
F(H,CreateThread,(H,U,DWORD(*)(H),H,DWORD,DWORD*)); F(void,ExitProcess,(DWORD)); F(void,Sleep,(DWORD)); F(U,GetTickCount64,(void));
F(int,BCryptGenRandom,(H,BYTE*,DWORD,DWORD)); F(int,BCryptOpenAlgorithmProvider,(H*,S,S,DWORD)); F(int,BCryptCreateHash,(H,H*,BYTE*,DWORD,BYTE*,DWORD,DWORD));
F(int,BCryptHashData,(H,BYTE*,DWORD,DWORD)); F(int,BCryptFinishHash,(H,BYTE*,DWORD,DWORD)); F(int,BCryptDestroyHash,(H)); F(int,BCryptCloseAlgorithmProvider,(H,DWORD));
F(int,WinVerifyTrust,(H,const Guid*,Trust*));
F(int,MessageBoxW,(H,S,S,DWORD)); F(H,CreateWindowExW,(DWORD,S,S,DWORD,int,int,int,int,H,H,H,H));
F(L,DefWindowProcW,(H,DWORD,U,L)); F(unsigned short,RegisterClassW,(Class*)); F(int,PostMessageW,(H,DWORD,U,L)); F(void,PostQuitMessage,(int));
F(int,GetMessageW,(H,H,DWORD,DWORD)); F(int,TranslateMessage,(H)); F(L,DispatchMessageW,(H)); F(int,SetWindowTextW,(H,S)); F(L,SendMessageW,(H,DWORD,U,L));
F(int,wsprintfW,(W*,S,...)); F(H,LoadCursorW,(H,S)); F(int,InitCommonControlsEx,(DWORD*));
void *memset(void *v,int k,size_t n){BYTE *b=v;while(n--)*b++=k;return v;}
void *memcpy(void *v,const void *src,size_t n){BYTE *b=v;const BYTE *p=src;while(n--)*b++=*p++;return v;}
static const Guid verify={0xaac56b,0xcd44,0x11d0,{0x8c,0xc2,0,0xc0,0x4f,0xc2,0x95,0xee}};
#define BAD ((H)-1)
#define TITLE L"OmniRuntime · 设备组件"
static H window,label,bar,button,alg,payloadLock;
static volatile int cancel,installing;
static W payload[300],self[300],tool[300],cmd[16000],msg[320];
static DWORD reason;
static BYTE buf[65536];
static void status(S s,int progress){SetWindowTextW(label,s);SendMessageW(bar,0x402,progress,0);}
static int signedFile(S path,H h,int offline){
 TrustFile f={sizeof(f),path,h,0};
 Trust t={0}; t.size=sizeof(t); t.ui=2;t.choice=1;t.file=&f;
 t.flags=offline?0x1000:0x80;
 return WinVerifyTrust(BAD,&verify,&t)==0;
}

extern const BYTE __ImageBase[];
static int ownImageOK(S name){
 const BYTE *image=__ImageBase;
 DWORD nt=*(const DWORD *)(image+60);
 if(nt>0x1000 || *(const DWORD *)(image+nt)!=0x4550
    || *(const unsigned short *)(image+nt+24)!=0x20b)return 0;
 // PE32+ certificate table contains a file offset and size, both zero when absent.
 const DWORD *cert=(const DWORD *)(image+nt+24+112+4*8);
 if(!cert[0]&&!cert[1])return 1;
 return cert[0]&&cert[1]&&signedFile(name,0,1);
}
static H pinned(S path,DWORD size,const BYTE *digest,int pe,int offline){
 if(GetFileAttributesW(path)&0x410)return 0;
 H h=CreateFileW(path,0x80000000,1,0,3,0x200000,0);
 if(h==BAD)return 0;
 H hash=0;L bytes;BYTE result[32];int ok=0;
 if(!GetFileSizeEx(h,&bytes)||bytes<=0||(size&&bytes!=size)||BCryptCreateHash(alg,&hash,0,0,0,0,0))goto done;
 for(;;){
  DWORD n;if(cancel||!ReadFile(h,buf,sizeof(buf),&n,0))goto done;
  if(!n)break;
  if(BCryptHashData(hash,buf,n,0))goto done;
 }
 if(BCryptFinishHash(hash,result,32,0))goto done;
 for(int i=0;i<32;i++)if(digest[i]!=result[i])goto done;
 ok=!pe||signedFile(path,0,offline);
 done: if(hash)BCryptDestroyHash(hash);
 if(!ok){CloseHandle(h);return 0;}return h;
}
/* Drain helper stderr without writing user logs. Only short status lines reach
   the user. Preserve atomic install if the user asks to exit during commit. */
static char line[1024];
static int lineLen;
static void drain(H read){
 DWORD avail,n;
 for(int pass=0;pass<8;pass++){
  if(!PeekNamedPipe(read,0,0,0,&avail,0)||!avail)return;
  if(!ReadFile(read,buf,avail>4096?4096:avail,&n,0)||!n)return;
  for(DWORD i=0;i<n;i++){
   if(buf[i]==10||buf[i]==13){
    if(lineLen&&lineLen<sizeof(line)){
     int size=MultiByteToWideChar(65001,8,line,lineLen,msg,310);
     if(!size)size=MultiByteToWideChar(0,0,line,lineLen,msg,310);
     if(size>0){msg[size]=0;SetWindowTextW(label,msg);}
    }
    lineLen=0;
   }else if(buf[i]>=32&&lineLen<sizeof(line))line[lineLen++]=buf[i];
  }
 }
}
static int install(S path,S cwd){
 Security sec={sizeof(sec),0,1};
 H read,write;
 if(!CreatePipe(&read,&write,&sec,32768))return 0;
 H input=CreateFileW(L"NUL",0x80000000,3,&sec,3,0,0);
 Startup st={0};Proc p;DWORD code=1;
 st.size=sizeof(st);st.fields[7]=0x100;st.in=input;st.out=st.err=write;
 int ok=input!=BAD&&SetHandleInformation(read,1,0)&&
    CreateProcessW(path,cmd,0,0,1,0x08000000,0,cwd,&st,&p);
 CloseHandle(write);if(input!=BAD)CloseHandle(input);
 if(!ok){CloseHandle(read);return 0;}
 CloseHandle(p.thread);
 DWORD result;U warning=GetTickCount64()+480000;
 do {
  drain(read);
  if(GetTickCount64()>=warning){
   SetWindowTextW(label,L"准备时间超过 8 分钟，仍在等待。请检查网络，勿强制关闭。");
   warning=~(U)0;
  }
  result=WaitForSingleObject(p.process,100);
 }while(result==258);
 drain(read);CloseHandle(read);
 ok=result==0&&GetExitCodeProcess(p.process,&code)&&code==0;reason=code;
 CloseHandle(p.process);return ok;
}

static S prepare(void){
 DWORD n=GetModuleFileNameW(0,self,260);
 if(!n||n>215||self[1]!=L':')return L"请完整解压到本机较短路径，再打开安装程序。";
 if(!ownImageOK(self))return L"安装程序签名与文件不一致，请重新下载。";
 while(n&&self[n-1]!=L'\\')n--;
 for(DWORD i=0;i<n;i++)payload[i]=self[i];
 wsprintfW(payload+n,L"payload.zip");
 if(BCryptOpenAlgorithmProvider(&alg,L"SHA256",0,0))return L"Windows 无法启动完整性验证。";
 payloadLock=pinned(payload,0,payloadhash,0,0);
 if(!payloadLock)return L"安装文件缺失或版本不一致。请重新下载完整安装包并解压。";
 if(cancel)return 0;
 n=GetSystemDirectoryW(tool,260);
 if(!n||n>210)return L"无法确认系统工具路径，已停止。";
 static W cwd[260];for(DWORD i=0;i<n;i++)cwd[i]=tool[i];
 wsprintfW(tool+n,L"\\WindowsPowerShell\\v1.0\\powershell.exe");
 if(!SetEnvironmentVariableW(L"OMNI_PAYLOAD",payload))return L"无法验证组件路径。";
 if(MessageBoxW(window,L"只使用本机已有的 Python 3.12 或 3.13，不会另装 Python。首次准备设备依赖需从 PyPI 下载约 14 MB。继续吗？",TITLE,0x21)!=1){cancel=1;return 0;}
 if(cancel)return 0;
 installing=1;SetWindowTextW(button,L"检查中");
 status(L"正在检查已有的 Python 版本、签名与运行环境…",5);
 int off=wsprintfW(cmd,L"\"%s\" -NoLogo -NoProfile -NonInteractive -Command \"",tool);
 for(DWORD i=0;script[i];i++)cmd[off++]=script[i];
 cmd[off++]=L'"';cmd[off]=0;
 if(!install(tool,cwd)){
  if(reason==20)return L"没有找到已登记的 Python。需要 64 位 Python 3.12 或 3.13。不会另装 Python。";
  if(reason==21)return L"Python 版本或架构不兼容。此版支持 Windows x64 的 Python 3.12 和 3.13。";
  if(reason==22)return L"已有 Python 版本较低，请将它升级至 64 位 3.12 或 3.13。";
  if(reason==23)return L"无法读取 Python 安装信息。请从普通用户账户重试。";
  if(reason==30)return L"启动方提供的 Python 路径与版本不完整。请重新打开应用。（30）";
  if(reason==31)return L"未找到应用当前使用的 Python 登记。请在同一 Windows 账户重试。（31）";
  if(reason==32)return L"未能读取已登记的 Python 安装目录。请核对当前账户和安装记录。（32）";
  if(reason==33)return L"登记的 Python 启动程序与安装目录不一致。请检查现有安装。（33）";
  if(reason==34)return L"已登记的 Python 程序无法访问。请核对文件和当前账户权限。（34）";
  if(reason==35)return L"请关闭安装助手，使用普通权限打开应用。请勿以管理员身份启动。（35）";
  if(reason==36)return L"无法确认当前账户的应用目录。请在同一 Windows 账户重试。（36）";
  if(reason==37)return L"无法确认当前系统的程序目录。请检查 Windows 目录权限。（37）";
  if(reason==38)return L"Python 安装目录不符合当前账户和版本的要求。请核对现有安装。（38）";
  if(reason==39)return L"应用使用的 Python 与登记路径不一致。请重新打开应用后再试。（39）";
  if(reason==25)return L"未找到匹配的 Python 程序。请确认使用当前账户，且安装路径未变更。";
  if(reason==26)return L"Python 目录权限或文件布局异常，已保留现有安装。";
  if(reason==27)return L"无法确认 Python 官方发行者或文件完整性。请检查现有安装。";
  if(reason==28)return L"已安装的设备组件版本不匹配或已损坏。已保留原有文件。";
  if(reason==29)return L"Python 自检失败。请检查现有安装能否加载标准库。";
  return L"设备组件准备未完成。请检查网络和文件权限后重试，原有安装保留。";
 }
 return 0;
}
static DWORD worker(H unused){
 S error=prepare();
 if(payloadLock)CloseHandle(payloadLock);
 if(alg)BCryptCloseAlgorithmProvider(alg,0);
 PostMessageW(window,0x8001,0,(L)error);
 return 0;
}
static int result=1;
static L event(H win,DWORD id,U w,L l){
 if(id==16||(id==273&&w==100)){
  if(!installing){cancel=1;SetWindowTextW(label,L"正在取消并清理临时文件…");}
  return 0;
 }
 if(id==0x8001){
  if(!cancel&&l)MessageBoxW(win,(S)l,TITLE,0x10);
  else if(!cancel){
   status(L"设备组件已就绪",100);
   MessageBoxW(win,L"设备组件已就绪。请回到应用选择信号来源。真实设备仍需授权与实测。",TITLE,0x40);
   result=0;
  }
  PostQuitMessage(result);return 0;
 }
 return DefWindowProcW(win,id,w,l);
}
void start(void){
 if(!SetDefaultDllDirectories(0x800))ExitProcess(1);
 DWORD controls[2]={8,32};InitCommonControlsEx(controls);
 H instance=GetModuleHandleW(0);if(!instance)ExitProcess(1);
 Class wc={0};wc.fn=event;wc.name=L"OmniRuntimeBootstrap";wc.inst=instance;wc.bg=(H)6;wc.cursor=LoadCursorW(0,(S)32512);
 if(!RegisterClassW(&wc))ExitProcess(1);
 window=CreateWindowExW(0,wc.name,TITLE,0x10ca0000,0x80000000,0,500,190,0,0,instance,0);
 if(!window)ExitProcess(1);
 label=CreateWindowExW(0,L"STATIC",L"正在检查安装环境…",0x50000000,24,24,446,34,window,0,instance,0);
 bar=CreateWindowExW(0,L"msctls_progress32",0,0x50000000,24,62,436,18,window,0,instance,0);
 button=CreateWindowExW(0,L"BUTTON",L"取消",0x50000000,350,96,110,30,window,(H)100,instance,0);
 if(!label||!bar||!button)ExitProcess(1);
 H thread=CreateThread(0,0,worker,0,0,0);if(!thread)ExitProcess(1);CloseHandle(thread);
 U m[8];while(GetMessageW(m,0,0,0)>0){TranslateMessage(m);DispatchMessageW(m);}
 ExitProcess(result);
}
