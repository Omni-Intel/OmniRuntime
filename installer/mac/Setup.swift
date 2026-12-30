import AppKit

@main final class Setup:NSObject,NSApplicationDelegate {
    static func main(){
        let app=NSApplication.shared,delegate=Setup()
        app.setActivationPolicy(.regular)
        app.delegate=delegate
        withExtendedLifetime(delegate){app.run()}
    }
    let window=NSWindow(contentRect:NSRect(x:0,y:0,width:540,height:270),styleMask:[.titled,.closable,.miniaturizable],backing:.buffered,defer:false)
    let heading=NSTextField(labelWithString:""),details=NSTextField(wrappingLabelWithString:"")
    let meter=NSProgressIndicator()
    let primary=NSButton(),secondary=NSButton()
    var action:(()->Void)?
    var blocked=false
    let archive=Bundle.main.bundleURL.appendingPathComponent("Contents/Resources/payload.zip")
    func applicationDidFinishLaunching(_ notification:Notification){
        #if OFFICE_MANUAL
        window.title="OmniRuntime · 系统环境内测 R2 · 禁止分发"
        #else
        window.title="OmniRuntime · 设备组件"
        #endif
        heading.font = .systemFont(ofSize:23,weight:.semibold)
        details.font = .systemFont(ofSize:15);details.textColor = .secondaryLabelColor
        heading.frame=NSRect(x:30,y:197,width:480,height:36)
        details.frame=NSRect(x:30,y:100,width:480,height:90)
        meter.frame=NSRect(x:30,y:80,width:480,height:16)
        for view in [heading,details,meter,primary,secondary] {window.contentView?.addSubview(view)}
        for button in [primary,secondary]{button.target=self;button.bezelStyle = .rounded}
        primary.frame=NSRect(x:344,y:21,width:174,height:40);primary.keyEquivalent="\r"
        secondary.frame=NSRect(x:210,y:21,width:134,height:40)
        primary.action=#selector(go);secondary.action=#selector(cancel)
        window.center();window.makeKeyAndOrderFront(nil);NSApp.activate(ignoringOtherApps:true)
        inspect()
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender:NSApplication)->Bool{true}
    func applicationShouldTerminate(_ sender:NSApplication)->NSApplication.TerminateReply{
        blocked ? .terminateCancel : .terminateNow
    }
    @objc func go(){action?()}
    @objc func cancel(){window.close()}
    func display(_ name:String,_ body:String,_ button:String="",_ next:(()->Void)?=nil,cancellable:Bool=false,locked:Bool=false){
        blocked=locked;window.standardWindowButton(.closeButton)?.isEnabled = !locked
        heading.stringValue=name;details.stringValue=body
        primary.title=button;primary.isHidden=button.isEmpty;action=next
        secondary.title="稍后";secondary.isHidden = !cancellable
        meter.stopAnimation(nil);meter.isHidden = !button.isEmpty
        meter.isIndeterminate=true
        if !meter.isHidden {meter.startAnimation(nil)}
    }
    func failed(_ error:Error){
        display("暂时无法继续",(error as? SetupError)?.message ?? "请检查文件权限、可用空间和系统要求，再重试。","重试",inspect)
    }
    func background<T>(_ work:@escaping ()throws->T,then:@escaping (T)->Void){
        DispatchQueue.global(qos:.userInitiated).async {
            let result=Result{try work()}
            DispatchQueue.main.async {
                switch result {case .success(let value):then(value);case .failure(let error):self.failed(error)}
            }
        }
    }
    func inspect(){
        display("正在检查此 Mac","确认软件来源并查找可复用的运行环境，不会连接设备。")
        let app=Bundle.main.bundleURL,zip=archive
        background({
            try Trust.verifyApp(app)
            try Trust.verifyFile(zip,Build.digest)
            return try Trust.locate() != nil
        }){present in
            if present {
                self.display("准备设备组件","已找到兼容的 Python 3.12，将直接使用。首次需要下载约 16 MB 组件依赖。不会改动 Python 或连接设备。","继续",self.install,cancellable:true)
            } else {
                self.display("请检查 Python 版本",Trust.upgrade,"重新检查",self.inspect,cancellable:true)
            }
        }
    }
    func install(){
        display("正在准备设备组件","正在确认运行环境，请稍候。",locked:true)
        let zip=archive
        background({
            guard let engine=try Trust.locate() else {throw SetupError(Trust.upgrade)}
            try Trust.verifyFile(zip,Build.digest)
            let p=Process(),pipe=Pipe()
            p.executableURL=engine;p.arguments=["-ISB","-X","pycache_prefix=/dev/null",zip.path,"--engine",engine.path]
            p.environment=["HOME":Trust.fm.homeDirectoryForCurrentUser.path,"PATH":"/usr/bin:/bin","TMPDIR":Trust.fm.temporaryDirectory.path]
            p.currentDirectoryURL=URL(fileURLWithPath:"/")
            p.standardError=pipe;p.standardOutput=FileHandle.nullDevice;p.standardInput=FileHandle.nullDevice
            try p.run()
            DispatchQueue.global().asyncAfter(deadline:.now()+600){if p.isRunning {p.terminate()}}
            var last=""
            while true{
                let data=pipe.fileHandleForReading.availableData
                if data.isEmpty {break}
                let line=String(String(decoding:data,as:UTF8.self).split(separator:"\n").last?.prefix(120) ?? "")
                last=line
                DispatchQueue.main.async {self.details.stringValue=line}
            }
            p.waitUntilExit()
            guard p.terminationReason == .exit,p.terminationStatus==0 else{
                throw SetupError(p.terminationStatus==2 && !last.isEmpty ? last:"准备失败或超时，请检查系统权限和磁盘空间后重试。")
            }
            return last.contains("复用")
        }){reuse in
            self.display("设备组件已就绪",(reuse ? "已复用现有组件。":"已完成安装。")+"可在 Wave 中选择信号来源。真实设备还需完成受信客户端验证和单独授权。","完成",{NSApp.terminate(nil)})
        }
    }
}
