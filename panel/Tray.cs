using System;
using System.Drawing;
using System.Windows.Forms;
using System.Diagnostics;
using System.IO;
using System.Threading;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
class Funes:ApplicationContext {
 static string dir=AppDomain.CurrentDomain.BaseDirectory;
 static string path=Application.ExecutablePath;
 static string link=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Startup),"Funes Admin.lnk");
 static string address="http://127.0.0.1:8787/";
 static string token;
 static bool trial=Environment.GetEnvironmentVariable("FUNES_UPDATE_TRIAL")!=null;
 static EventWaitHandle ev;
 static Mutex mutex;
 static string file(string s){return Path.Combine(dir,s);}
 static bool Has(string s){return File.Exists(file(s));}
 static void Signal(string s){File.WriteAllText(file(s),"1");}
 static void Startup(bool enable) {
    dynamic ws=Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
    dynamic sh=ws.CreateShortcut(link);
    if(enable){sh.TargetPath=path; sh.WorkingDirectory=dir;sh.Arguments="--tray"; sh.Description="Funes Work";sh.Save();}
    else if(File.Exists(link) && String.Equals(sh.TargetPath,path,StringComparison.OrdinalIgnoreCase)) File.Delete(link);
 }
 [STAThread] static void Main(string[] args){
    Directory.SetCurrentDirectory(dir);
    Application.EnableVisualStyles();
    bool first;
    mutex=new Mutex(true,@"Local\FunesWork8787",out first);
    ev=new EventWaitHandle(false,EventResetMode.AutoReset,@"Local\FunesWorkOpen");
    if(args.Length>0 && args[0]=="--copies")Signal("copies.flag"); if(!first){if(args.Length==0 || Has("copies.flag"))ev.Set();return;}
    try { Application.Run(new Funes(args)); } catch(Exception e){if(!trial)MessageBox.Show(e.Message,"Funes");}
    finally{mutex.ReleaseMutex();}
 }
 NotifyIcon tray=new NotifyIcon();
 Process server;
 System.Windows.Forms.Timer timer=new System.Windows.Forms.Timer();
 bool open,busy;
 ToolStripMenuItem state,pause,auto;
 Icon green,amber;
 [DllImport("user32.dll")] static extern bool DestroyIcon(IntPtr h);
 static Icon Logo(Color c) {
    using(Bitmap b=new Bitmap(64,64))using(Graphics g=Graphics.FromImage(b)){
      g.SmoothingMode=System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
      g.FillEllipse(new SolidBrush(Color.FromArgb(78,66,201)),1,1,62,62);
      g.FillRectangle(Brushes.White,18,15,29,8);g.FillRectangle(Brushes.White,18,22,9,28);g.FillRectangle(Brushes.White,25,30,16,7);
      g.FillEllipse(new SolidBrush(c),39,39,24,24);
      IntPtr h=b.GetHicon(); Icon i=(Icon)Icon.FromHandle(h).Clone(); DestroyIcon(h);return i;
    }
 }
 void Go(){open=true;}
 void Quit(){
    if(busy){MessageBox.Show("Подождите завершения текущей операции.","Funes");return;}
    Signal("exit.flag");
 }
 Funes(string[] args){
   open=args.Length==0 || Has("copies.flag");
   if(args.Length>0 && args[0]=="--install")Startup(true);
   byte[] key=new byte[32];using(var rng=RandomNumberGenerator.Create())rng.GetBytes(key);
   token=BitConverter.ToString(key).Replace("-","");
   foreach(string s in new[]{"ready.flag","exit.flag","open-folder.flag"})if(Has(s))File.Delete(file(s));
   var start=new ProcessStartInfo(file(@"runtime\pythonw.exe"),"-B panel\\server.py");
   start.WorkingDirectory=dir;start.UseShellExecute=false;start.CreateNoWindow=true;
   start.EnvironmentVariables["FUNES_PANEL_KEY"]=token;
   start.EnvironmentVariables["FUNES_PARENT"]=Process.GetCurrentProcess().Id.ToString();
   server=Process.Start(start);
   green=Logo(Color.MediumSpringGreen);amber=Logo(Color.Orange);
   tray.Icon=amber;tray.Text="Funes - запуск";
   var menu=new ContextMenuStrip();
   state=new ToolStripMenuItem("Запуск...");state.Enabled=false;menu.Items.Add(state);
   menu.Items.Add("Открыть панель",null,(s,e)=>Go());
   menu.Items.Add("Синхронизировать",null,(s,e)=>Signal("now.flag"));
   pause=new ToolStripMenuItem("Приостановить");pause.Click+=(s,e)=>{if(Has("pause-sync.flag"))File.Delete(file("pause-sync.flag"));else Signal("pause-sync.flag");};menu.Items.Add(pause);
   menu.Items.Add("Открыть папку",null,(s,e)=>Process.Start("explorer.exe","\""+dir.TrimEnd('\\')+"\""));
   auto=new ToolStripMenuItem("Запуск при входе");auto.Click+=(s,e)=>Startup(!auto.Checked);menu.Items.Add(auto);
   menu.Items.Add(new ToolStripSeparator());menu.Items.Add("Выход",null,(s,e)=>Quit());
   tray.ContextMenuStrip=menu;tray.DoubleClick+=(s,e)=>Go();tray.Visible=true;
   timer.Interval=700;timer.Tick+=(s,e)=>Tick();timer.Start();
 }
 void Tick(){
   if(server.HasExited){timer.Stop();tray.Visible=false;tray.Dispose();if(server.ExitCode!=0 && !trial) MessageBox.Show("Панель не запустилась. Проверьте порт 8787 и panel-error.log.","Funes");ExitThread();return;}
   if(ev.WaitOne(0))open=true;
   try{
    if(Has("startup-on.flag")||Has("startup-off.flag")){
     Startup(Has("startup-on.flag"));File.Delete(file("startup-on.flag"));File.Delete(file("startup-off.flag"));
    }
    auto.Checked=File.Exists(link);
    if(Has("open-folder.flag")){File.Delete(file("open-folder.flag")); Process.Start("explorer.exe","\""+file("Copies")+"\"");}
    busy=Has("busy.flag");
    bool paused=Has("pause-sync.flag");
    pause.Text=paused?"Возобновить":"Приостановить";
    string title=busy?"Идет обработка":paused?"Пауза":Has("problem.flag")?"Проверьте журнал":Has("ready.flag")?"Панель работает":"Запуск...";
    tray.Icon=paused||busy||Has("problem.flag")?amber:green;
    tray.Text="Funes - "+title;state.Text=title;
    if(open && Has("ready.flag")){open=false;Process.Start(address+"#"+token+(Has("copies.flag")?"/copies":""));File.Delete(file("copies.flag"));}
   }catch(IOException){}
 }
}
