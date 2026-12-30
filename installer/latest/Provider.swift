import Foundation
import CryptoKit
import Darwin

struct SetupIssue:LocalizedError {
    let message:String
    init(_ message:String){self.message=message}
    var errorDescription:String?{message}
}

final class ComponentTransfer {
    var update:(String,Double?)->Void={label,_ in print(label)}
    var cancelled:Bool{false}
    func check() throws {}
}
enum RuntimePin {
    static let version="2026.12.30.1"
    static let api="omni.device-hub/2"
    static let manifest="ff45c07b0a20e8fc1100b93c6588f6aa1b78a19e29ebe3e2fc2cbf80a501f596"
    static let name="OmniRuntime-2026.12.30.1.zip"
    static let sha256="3a2ab0cda770ebc3c7a4098900ae976a94180f4e041781e9e052ffd96ed51bbc"
    static let size=799813
    static let url=URL(string:"https://github.com/Omni-Intel/OmniRuntime/releases/download/v"+version+"/"+name)!
    static var sizeText:String {ByteCountFormatter.string(fromByteCount:Int64(size),countStyle:.file)}
}
enum MacTrust {
    // System-wide entry points only. Never execute an interpreter from cwd,
    // a project virtualenv or a login shell before validating its identity.
    static let candidates = ["/usr/local/bin/python3","/opt/homebrew/bin/python3","/usr/bin/python3","/usr/local/bin/python3.12","/opt/homebrew/bin/python3.12","/Library/Frameworks/Python.framework/Versions/3.12/bin/python3.12"]
    static func locate(_ paths:[String]=candidates) throws -> URL? {
        var seen=Set<String>()
        var last:Error?
        for path in paths {
            let entry=URL(fileURLWithPath:path).resolvingSymlinksInPath()
            guard entry.lastPathComponent=="python3.12",fm.isExecutableFile(atPath:entry.path),seen.insert(entry.path).inserted else{continue}
            let base=entry.deletingLastPathComponent().deletingLastPathComponent()
            guard entry.path==base.appendingPathComponent("bin/python3.12").path else {continue}
            do{
                try verifyFramework(base)
                let report=try check(entry.path,["-ISB","-X","pycache_prefix=/dev/null","-c","import sys,platform;print(sys.implementation.name,sys.version_info[:2]==(3,12),platform.machine())"],"无法使用此 Python，请检查运行环境。")
                guard report.trimmingCharacters(in:.whitespacesAndNewlines)=="cpython True arm64" else {throw fail("当前设备组件需要 Apple 芯片版 Python 3.12。")}
                return entry
            }catch{last=error}
        }
        if let last=last {throw last}
        return nil
    }
    static let publisher="Python Software Foundation (BMM5U3QVKW)"
    static var fm: FileManager { FileManager.default }
    static func fail(_ message:String) -> SetupIssue { SetupIssue(message) }

    @discardableResult
    static func check(_ cmd:String,_ args:[String],_ message:String) throws ->String {
        let task=Process(),pipe=Pipe(),done=DispatchSemaphore(value:0)
        task.executableURL=URL(fileURLWithPath:cmd)
        task.arguments=args
        task.environment=["PATH":"/usr/bin:/bin","LC_ALL":"C","LANG":"C"]
        task.standardInput=FileHandle.nullDevice
        task.standardOutput=pipe;task.standardError=pipe
        task.terminationHandler={_ in done.signal()}
        try task.run()
        guard done.wait(timeout:.now()+40) == .success else {
            task.terminate()
            throw fail("系统验证超时，请联网重试。")
        }
        let report=String(decoding:pipe.fileHandleForReading.readDataToEndOfFile(),as:UTF8.self)
        guard task.terminationStatus==0 else {throw fail(message)}
        return report
    }
    static func verifyCode(_ file:URL,team:String,id:String) throws {
        guard !team.isEmpty else {throw fail("无法确认组件发行者。")}
        let req="anchor apple generic and certificate leaf[subject.OU] = \"\(team)\" and identifier \"\(id)\" and notarized"
        try check("/usr/bin/codesign", ["--verify","--strict","--all-architectures","-R="+req,file.path],
                  "软件来源、完整性或 Apple 公证未通过验证。请保留系统保护。")
    }
    static func assess(_ file:URL,kind:String,origin:String) throws {
        let message="macOS 未认可此软件的发行者或公证。请停止安装。"
        let report=try check("/usr/sbin/spctl",["--assess","--type",kind,"-vv",file.path],message)
        guard report.contains("source=Notarized Developer ID"),report.contains("origin=Developer ID "+origin) else {throw fail(message)}
    }
    // The Python.org installer adds documentation, pip and caches after the
    // signed framework is extracted. Pin the executable tree of that exact
    // notarized package. Invoke it in isolation, without site or cache imports.
    static func verifyFramework(_ dir:URL) throws {
        let app=dir.appendingPathComponent("Resources/Python.app")
        guard dir.resolvingSymlinksInPath().path == dir.path else { throw fail("Python 安装目录指向了其他位置，已保留现有安装。") }
        let mismatch=fail("本机 无法核验现有 Python 3.12 的核心文件。请检查来源或更新现有环境，不要关闭系统保护。")
        func hex(_ bytes:SHA256.Digest)->String { bytes.map {String(format:"%02x",$0)}.joined() }
        var records=[String]()
        func visit(_ folder:URL,_ prefix:String)throws{
            for name in try fm.contentsOfDirectory(atPath:folder.path){
                let key=prefix+name
                let file=folder.appendingPathComponent(name)
                let attrs=try fm.attributesOfItem(atPath:file.path)
                switch attrs[.type] as? FileAttributeType {
                case .typeDirectory:
                    if key=="Resources/English.lproj/Documentation" || key=="lib/python3.12/site-packages" || name=="__pycache__" {continue}
                    try visit(file,key+"/")
                case .typeSymbolicLink:
                    let target=try fm.destinationOfSymbolicLink(atPath:file.path)
                    if key=="share/doc/python3.12/html" && target=="../../../Resources/English.lproj/Documentation" {continue}
                    records.append(key+"\0link:"+target+"\0")
                case .typeRegular:
                    if key=="bin/pip3" || key=="bin/pip3.12" {continue}
                    let h=hex(SHA256.hash(data:try Data(contentsOf:file,options:.mappedIfSafe)))
                    records.append(key+"\0"+h+"\0")
                default:throw mismatch
                }
            }
        }
        try visit(dir,"")
        let bytes=Data(records.sorted{$0.utf8.lexicographicallyPrecedes($1.utf8)}.joined().utf8)
        if hex(SHA256.hash(data:bytes)) != "1e463683d9e3fb168ec15a1d33a4643462bcb9942097fd5b779dec391ffd49e1" {
            // Other compatible signed PSF builds must independently satisfy the
            // original strict framework signature and notarization check.
            do { try verifyCode(dir.appendingPathComponent("Python"),team:"BMM5U3QVKW",id:"org.python.python") }
            catch {throw mismatch}
        }
        try verifyCode(dir.appendingPathComponent("bin/python3.12"),team:"BMM5U3QVKW",id:"python3")
        try verifyCode(app,team:"BMM5U3QVKW",id:"org.python.python")
        try assess(app,kind:"execute",origin:"Application: "+publisher)
    }

}
// Generated, reviewed API catalog. Never take executable paths or code hashes
// from an installation that has not passed the frozen distribution policy.
struct CompatibleEngine {
    let version, manifest, digest, encoded: String
    let inventory: Int
    let scope:String?
    let serviceFolder:String
    var parts:[Int] { version.split(separator:".").compactMap{Int($0)} }
    static let published = CompatibleEngine(version:RuntimePin.version,manifest:RuntimePin.manifest,
        digest:ReleaseRelay.digest,encoded:ReleaseRelay.encoded,inventory:976,scope:"device-adapters",serviceFolder:"service")
    // The release pin is only a verified installer fallback. Signed installed
    // providers take precedence and may be newer or older than that fallback.
    static func installed(_ root:URL)throws->CompatibleEngine {
        guard let b=try RuntimeBinding.discover(root) else{return published}
        guard let version=b["version"] as? String,let manifest=b["manifest"] as? String,
              let digest=b["relay"] as? String,let count=b["inventory"] as? Int else{throw RuntimeBinding.Issue.invalid}
        let file=root.appendingPathComponent("clients/").appendingPathComponent(digest).appendingPathComponent("runtime_link.pyc")
        let bytes=try Data(contentsOf:file)
        guard SHA256.hash(data:bytes).map({String(format:"%02x",$0)}).joined()==digest else{throw RuntimeBinding.Issue.invalid}
        return CompatibleEngine(version:version,manifest:manifest,digest:digest,encoded:bytes.base64EncodedString(),
                                inventory:count,scope:"device-adapters",serviceFolder:"service")
    }
    // v1 works independently. Only a v2 start requires a declared local channel capability.
}

extension DeviceComponent {
    // Test only for actual competing ownership. A stale zero-length file is not a lease.
    // Don't open data streams or alter the foreign runtime's record, lock, or process.
    func checkOtherServices(for chosen:CompatibleEngine)throws{
        let busy=SetupIssue("其他应用正在使用另一版设备组件。请等它结束连接后重试，已保留当前采集。")
        let unavailable=SetupIssue("无法确认其他设备组件的状态。请检查组件权限后重试。")
        for name in try fm.contentsOfDirectory(atPath:root.path)
            where name=="service" || name.range(of:#"\Ainternal-[0-9]+(?:\.[0-9]+){3}\z"#,options:.regularExpression) != nil {
            let parent=root.appendingPathComponent(name)
            let folder=name=="service" ? parent:parent.appendingPathComponent("service")

            guard safe(parent,.typeDirectory) else {throw unavailable}
            var info=stat()
            if lstat(folder.path,&info) != 0 {if errno==ENOENT {continue};throw unavailable}
            guard safe(folder,.typeDirectory) else {throw unavailable}
            let file=folder.appendingPathComponent("owner.lock")
            if lstat(file.path,&info) != 0 {if errno==ENOENT {continue};throw unavailable}
            guard safe(file,.typeRegular) else{throw unavailable}
            let fd=open(file.path,O_RDONLY|O_NOFOLLOW|O_CLOEXEC|O_NONBLOCK)
            guard fd>=0 else{throw unavailable}
            defer{Darwin.close(fd)}
            var opened=stat()
            guard fstat(fd,&opened)==0,opened.st_dev==info.st_dev,opened.st_ino==info.st_ino else{throw unavailable}
            if flock(fd,LOCK_SH|LOCK_NB) != 0 {
                if errno==EWOULDBLOCK{throw busy}
                throw unavailable
            }
            _=flock(fd,LOCK_UN)
        }
    }
}

final class DeviceComponent {
    let fm=FileManager.default
    var selected=CompatibleEngine.published
    var release:String{selected.version}
    let root:URL,legacy:URL
    init(root:URL,legacy:URL){self.root=root;self.legacy=legacy}
    var dest:URL{root.appendingPathComponent(release)}
    private(set) var engine:URL?
    private func safe(_ file:URL,_ type:FileAttributeType)->Bool{
        guard let meta=try? fm.attributesOfItem(atPath:file.path),
              meta[.type] as? FileAttributeType==type,
              (meta[.ownerAccountID] as? NSNumber)?.uint32Value==getuid(),
              let mask=meta[.posixPermissions] as? NSNumber,mask.intValue & 0o022==0 else{return false}
        return type != .typeRegular || (meta[.referenceCount] as? NSNumber)?.intValue==1
    }
    func checksum(_ data:Data)->String{SHA256.hash(data:data).map{String(format:"%02x",$0)}.joined()}
    func verifyTree(_ dir:URL)throws{
        let issue=SetupIssue("组件文件、版本或权限不符。已保留原安装，请联系支持。")
        let file=dir.appendingPathComponent("runtime.json")
        guard dir.path==dest.path,safe(root,.typeDirectory),safe(dir,.typeDirectory),safe(file,.typeRegular),
              let manifest=try? Data(contentsOf:file),checksum(manifest)==selected.manifest,
              let doc=try? JSONSerialization.jsonObject(with:manifest) as? [String:Any],
              doc["version"] as? String==release,doc["protocol"] as? String==RuntimePin.api,
              (selected.scope==nil ? doc["scope"]==nil : doc["scope"] as? String==selected.scope),
              var files=doc["files"] as? [String:String],files.count==selected.inventory,
              files["broker.pyc"] != nil else{throw issue}
        files["runtime.json"]=selected.manifest
        func visit(_ folder:URL,_ prefix:String)throws{
            for name in try fm.contentsOfDirectory(atPath:folder.path){
                let child=folder.appendingPathComponent(name),key=prefix+name
                if safe(child,.typeDirectory),files.keys.contains(where:{$0.hasPrefix(key+"/")}){
                    try visit(child,key+"/")
                }else{
                    guard safe(child,.typeRegular),let expected=files.removeValue(forKey:key),
                          let bytes=try? Data(contentsOf:child),checksum(bytes)==expected else{throw issue}
                }
            }
        }
        try visit(dir,"")
        guard files.isEmpty else{throw issue}
    }
    func existing()throws->URL?{
        // Only this exact canonical release is executable. Unrelated archives
        // or SDK revisions cannot grant access, and must not prevent its reuse.
        engine=nil
        selected=CompatibleEngine.published
        var rootInfo=stat()
        if lstat(root.path,&rootInfo)==0 {
            guard safe(root,.typeDirectory) else{throw SetupIssue("设备组件目录不安全，未修改原安装。")}
            for candidate in [try CompatibleEngine.installed(root)] {
                var installed=stat()
                let dir=root.appendingPathComponent(candidate.version)
                if lstat(dir.path,&installed) != 0 {
                    guard errno==ENOENT else{throw SetupIssue("无法读取组件，请检查访问权限。")}
                    continue
                }
                selected=candidate
                try verifyTree(dir)
                try checkOtherServices(for:candidate)
                guard let checked=try availableHost() else{return nil}
                engine=checked
                return dir
            }
        }else if errno != ENOENT{throw SetupIssue("无法检查组件目录，请检查访问权限。")}
        // Never opportunistically downgrade, migrate, or disturb another install.
        for folder in [root,legacy]{
            var st=stat()
            if lstat(folder.path,&st) != 0 {
                if errno==ENOENT {continue}
                throw SetupIssue("无法检查组件目录，请检查访问权限。")
            }
            guard safe(folder,.typeDirectory) else{throw SetupIssue("设备组件目录不安全，未修改原安装。")}
            for name in try fm.contentsOfDirectory(atPath:folder.path) where folder.path != root.path || name != release {
                if name.first?.isNumber==true || fm.fileExists(atPath:folder.appendingPathComponent(name+"/runtime.json").path){
                    let parts=name.split(separator:".",omittingEmptySubsequences:false).compactMap {Int($0)}
                    if parts.count==4 && parts.map({String($0)}).joined(separator:".")==name && parts.lexicographicallyPrecedes(selected.parts) {continue}
                    throw SetupIssue("本机已有不同的设备组件。请更新 安装器 后重试，现有设备和数据已保留。")
                }
            }
        }
        return nil
    }
    func trusted(_ dir:URL)->Bool {
        do{return try existing()?.path==dir.path}catch{return false}
    }
    // One 安装器 entry. Only the already verified interpreter and pinned release data
    // participate. No downloaded application, privilege escalation or extra wizard.
    private var offlineKit:URL? { payloadDirectory }
    var hasOfflineKit:Bool{offlineKit != nil}
    private func resource(_ path:URL,size:Int,sha:String)throws->Data {
        guard let resolved=realpath(path.path,nil) else {throw Standalone.invalid}
        defer{free(resolved)}
        guard String(cString:resolved)==path.path else {throw Standalone.invalid}
        let fd=open(path.path,O_RDONLY|O_NONBLOCK|O_NOFOLLOW|O_CLOEXEC)
        guard fd>=0 else{throw Standalone.invalid}
        let handle=FileHandle(fileDescriptor:fd,closeOnDealloc:true)
        var st=stat()
        guard fstat(fd,&st)==0,st.st_mode & S_IFMT==S_IFREG,st.st_nlink==1 else{throw Standalone.invalid}
        let count=Int(st.st_size)
        defer{try? handle.close()}
        guard count==size,let bytes=try handle.read(upToCount:size),bytes.count==size,checksum(bytes)==sha else{
            throw SetupIssue("随 安装器 附带的设备组件不完整或摘要不符，已停止。")
        }
        return bytes
    }
    func provision(_ data:Data, with engine:URL, transfer:ComponentTransfer)throws {
        guard data.count==RuntimePin.size,checksum(data)==RuntimePin.sha256 else{
            throw SetupIssue("组件与此版 安装器 不匹配，已停止准备。请检查更新。")
        }
        try transfer.check()
        let stage=fm.temporaryDirectory.resolvingSymlinksInPath().appendingPathComponent("Mochi-"+UUID().uuidString)
        guard mkdir(stage.path,0o700)==0 else{throw SetupIssue("无法写入临时文件，请检查磁盘空间。")}
        defer{try? fm.removeItem(at:stage)}
        guard safe(stage,.typeDirectory) else{throw SetupIssue("无法确认临时文件夹权限，未安装。")}
        let payload=stage.appendingPathComponent("payload.zip")
        try data.write(to:payload,options:.withoutOverwriting)
        guard chmod(payload.path,0o600)==0,safe(payload,.typeRegular),checksum(try Data(contentsOf:payload))==RuntimePin.sha256 else{throw SetupIssue("无法核对组件文件。")}
        let args:[String]
        if let kit=offlineKit{
            let setup=try resource(kit.appendingPathComponent("runtime_setup.py"),size:19905,sha:"7ef7d94b6015cb05a4390ed4ad74992e17ca19a5b5c3ff9bee3ec086c3e62795")
            let py=stage.appendingPathComponent("runtime_setup.py")
            try setup.write(to:py,options:.withoutOverwriting)
            guard chmod(py.path,0o600)==0,checksum(try Data(contentsOf:py))==checksum(setup) else{throw SetupIssue("无法核对本地安装程序。")}
            let wheels=stage.appendingPathComponent("wheels")
            try fm.createDirectory(at:wheels,withIntermediateDirectories:false,attributes:[.posixPermissions:0o700])
            let pins:[(String,Int,String)]=[
                ("numpy-2.2.6-cp312-cp312-macosx_11_0_arm64.whl",14119362,"de749064336d37e340f640b05f24e9e3dd678c57318c7289d222a8a2f543e90c"),
                ("omnibci-0.4.0-py3-none-any.whl",45809,"baba32506aec2b863b456036fa409b7eca95278d428d844f51019a8fd10e5d6c"),
                ("omnibci_eeg8-0.4.0-cp311-abi3-macosx_11_0_arm64.whl",1433650,"37a4eb0cf2221599a7f79da57c772703e0ca9fe20aabdcf991dffbbd8e6eb21f"),
                ("websockets-15.0.1-py3-none-any.whl",169743,"f7a866fbc1e97b5c617ee4116daaa09b722101d4a3c170c787450ba409f9736f")]
            for (index,pin) in pins.enumerated(){
                try transfer.check();transfer.update("正在核对随包依赖 "+String(index+1)+"/"+String(pins.count),nil)
                let value=try resource(kit.appendingPathComponent("wheels").appendingPathComponent(pin.0),size:pin.1,sha:pin.2)
                let target=wheels.appendingPathComponent(pin.0);try value.write(to:target,options:.withoutOverwriting)
                guard chmod(target.path,0o600)==0,checksum(try Data(contentsOf:target))==pin.2 else{throw SetupIssue("随包依赖校验失败。")}
            }
            // The verified Runtime installer is called directly with local
            // pinned wheels. Never invoke its separate network transport.
            let driver="""
            import pathlib, json, os, importlib.util, threading, signal
            stage=pathlib.Path.cwd(); cancel=threading.Event()
            signal.signal(signal.SIGTERM,lambda *_:cancel.set())
            def notify(phase,text):
                p=stage/'status.tmp'
                p.write_text(json.dumps(dict(phase=phase,text=text),ensure_ascii=False))
                os.replace(p,stage/'status')
            try:
                spec=importlib.util.spec_from_file_location('reviewed_runtime_setup',stage/'runtime_setup.py')
                module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
                base=pathlib.Path.home()/'Library/Application Support/OmniRuntime'
                module.prepare(base,stage/'payload.zip',stage/'wheels',cancel,lambda text:notify('working',text))
                notify('ready','设备组件准备完成。')
            except Exception:
                notify('error','离线设备组件未能准备完成，已保留现有安装，请重试。')
                raise SystemExit(1)
            """
            args=["-ISB","-X","pycache_prefix=/dev/null","-c",driver]
        }else{
            throw SetupIssue("缺少本地组件。")
        }
        let home=root.deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        guard root.path==home.appendingPathComponent("Library/Application Support/OmniRuntime").path,
              safe(home,.typeDirectory) else{throw SetupIssue("无法核实本机设备组件目录，已保留当前安装。")}
        let runner=Process()
        runner.executableURL=engine
        runner.currentDirectoryURL=stage
        runner.arguments=args
        runner.environment=["PATH":"/usr/bin:/bin","HOME":home.path]
        runner.standardInput=FileHandle.nullDevice
        let status=stage.appendingPathComponent("status")
        func readStatus()->[String:String]?{
            guard safe(status,.typeRegular),let bytes=try? Data(contentsOf:status),bytes.count<2048 else{return nil}
            return try? JSONDecoder().decode([String:String].self,from:bytes)
        }
        let clock=ProcessInfo.processInfo
        let end=clock.systemUptime+660
        var stopped=false,previous=""
        try transfer.check()
        try runner.run()
        while runner.isRunning {
            if !stopped && (transfer.cancelled || clock.systemUptime>end){
                stopped=true
                runner.terminate()
            }
            if !stopped,let state=readStatus(),state["phase"]=="working",let text=state["text"],text != previous{
                previous=text
                var fraction:Double?
                if let token=text.split(separator:" ").first(where:{$0.hasSuffix("%")}),let v=Double(token.dropLast()),(0...100).contains(v){fraction=v/100}
                transfer.update(text,fraction)
            }
            Thread.sleep(forTimeInterval:0.09)
        }
        runner.waitUntilExit()
        try transfer.check()
        if stopped{throw SetupIssue("设备组件准备超时，请检查网络后重试。")}
        let state=readStatus()
        guard runner.terminationStatus==0,state?["phase"]=="ready" else{
            throw SetupIssue(state?["phase"]=="error" ? state!["text"] ?? "准备失败，请重试。" : "设备准备中断，请重试。")
        }
    }
    // The installer publishes the detached receipt only for the exact
    // verified bootstrap payload. Never replace an independent installation.
    func registerBootstrap()throws {
        guard selected.version==RuntimePin.version,let kit=offlineKit else{return}
        let fd=open(root.path,O_RDONLY|O_DIRECTORY|O_NOFOLLOW|O_CLOEXEC)
        guard fd>=0 else{throw RuntimeBinding.Issue.invalid}
        defer{Darwin.close(fd)}
        guard flock(fd,LOCK_EX|LOCK_NB)==0 else{throw SetupIssue("设备组件正在更新，请稍后重试。")}
        defer{_ = flock(fd,LOCK_UN)}
        let prior=try RuntimeBinding.discover(root)
        if prior?["relay"] as? String==selected.digest{return}
        if let v=prior?["version"] as? String {
            guard v.split(separator:".").compactMap({Int($0)}).lexicographicallyPrecedes(selected.parts)
                else{throw RuntimeBinding.Issue.invalid}
        }
        try checkOtherServices(for:selected)
        _ = try ReleaseRelay.install(in:self)
        let json=try Data(contentsOf:kit.appendingPathComponent("api-1.json"))
        let sig=try Data(contentsOf:kit.appendingPathComponent("api-1.sig"))
        guard checksum(json)=="e4754f878d6792cdd25248f42442dc1eeb60012564990936485f69da9dd635a7",checksum(sig)=="b292106a81a0c55dd4c5db47767bd22be48d67cc5e5db7c7a65ff4ab3934c394" else{throw RuntimeBinding.Issue.invalid}
        let receipt=root.appendingPathComponent("api-1.json"),signature=root.appendingPathComponent("api-1.sig")
        let old=try prior.map{_ in (try Data(contentsOf:receipt),try Data(contentsOf:signature))}
        do {
            try sig.write(to:signature,options:.atomic)
            try json.write(to:receipt,options:.atomic)
            guard try RuntimeBinding.discover(root)?["relay"] as? String==selected.digest else{throw RuntimeBinding.Issue.invalid}
        }catch{
            if let old{try old.1.write(to:signature,options:.atomic);try old.0.write(to:receipt,options:.atomic)}
            else{try? fm.removeItem(at:receipt);try? fm.removeItem(at:signature)}
            throw error
        }
    }
}

// Unmodified Astral CPython. Download only on first device preparation if a
// verified PSF 3.12 is absent. This is a dependency, never a second service.
private enum Standalone {
    static let url=URL(string:"https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.12.16%2B20261215-aarch64-apple-darwin-install_only_stripped.tar.gz")!
    static let archive="608715a9847420a9928bdf8d2fb8138b85fdd688880a5f957c25513160597255"
    static let size=22754654
    static let folder="host-cpython-3.12.16-macos-arm64-608715a98474"
    static let inventory="81975b910198f3522323da2e238bc9885028147d327d66f416528d01978378d5"
    static let invalid=SetupIssue("本机运行组件的文件或权限不符。已保留原件，请检查后重试。")
}

extension DeviceComponent {
    private var host:URL{root.appendingPathComponent(Standalone.folder)}

    // No new trust based on a path or a receipt. Hash every file, directory
    // and exact sibling link at each launch before executing any local bytes.
    private func verifyHost(_ folder:URL,_ transfer:ComponentTransfer?)throws->URL {
        var records=[String]()
        let issue=Standalone.invalid
        guard safe(folder,.typeDirectory),folder.resolvingSymlinksInPath().path==folder.path else{throw issue}
        var total:Int64=0
        func visit(_ parent:URL,_ prefix:String)throws{
            for name in try fm.contentsOfDirectory(atPath:parent.path) {
                try transfer?.check()
                guard records.count<1917,prefix.utf8.count<1024 else{throw issue}
                let child=parent.appendingPathComponent(name),key=prefix+name
                var st=stat()
                guard lstat(child.path,&st)==0,st.st_uid==getuid() else{throw issue}
                let item:String
                switch st.st_mode & S_IFMT {
                case S_IFDIR:
                    guard safe(child,.typeDirectory) else{throw issue}
                    item="dir"
                    try visit(child,key+"/")
                case S_IFLNK:
                    let target=try fm.destinationOfSymbolicLink(atPath:child.path)
                    guard !target.contains("/"),target != ".",target != ".." else{throw issue}
                    item="link:"+target
                case S_IFREG:
                    total+=st.st_size
                    guard total<=128*1024*1024,safe(child,.typeRegular) else{throw issue}
                    item=checksum(try Data(contentsOf:child,options:.mappedIfSafe))
                default:throw issue
                }
                records.append(key+"\0"+item+"\0")
            }
        }
        try visit(folder,"")
        guard records.count==1917,checksum(Data(records.sorted{$0.utf8.lexicographicallyPrecedes($1.utf8)}.joined().utf8))==Standalone.inventory else{throw issue}
        try transfer?.check()
        let exe=folder.appendingPathComponent("bin/python3.12")
        try MacTrust.check("/usr/bin/codesign",["--verify","--strict","--all-architectures",exe.path],"系统未通过运行组件完整性检查，已停止。")
        let probe="import sys,platform,ssl,ctypes,sqlite3;print(sys.implementation.name,sys.version_info[:3]==(3,12,16),platform.machine(),sys.base_prefix)"
        let result=try MacTrust.check(exe.path,["-ISB","-X","pycache_prefix=/dev/null","-c",probe],"运行环境不可用，请保留系统保护并重试。")
        guard result=="cpython True arm64 "+folder.path+"\n" else{throw issue}
        return exe
    }

    // The matching shared broker can remain alive for another local app.
    // Its peer contract requires identical, verified interpreter images.
    // Inspect only the owner lock/identity; never execute a path from a
    // record, signal an existing process, unlink its socket, or relax peer checks.
    private func activeSharedHost(_ transfer:ComponentTransfer?=nil)throws->URL? {
        let folder=root.appendingPathComponent(selected.serviceFolder,isDirectory:true)
        let lockFile=folder.appendingPathComponent("owner.lock")
        var meta=stat()
        if lstat(lockFile.path,&meta) != 0 {
            if errno==ENOENT{return nil}
            throw SetupIssue("无法确认当前共享设备服务状态。")
        }
        guard safe(folder,.typeDirectory),safe(lockFile,.typeRegular) else{throw SetupIssue("共享设备服务记录不安全，已停止。")}
        let fd=open(lockFile.path,O_RDONLY|O_NOFOLLOW|O_CLOEXEC|O_NONBLOCK)
        guard fd>=0 else{throw SetupIssue("无法读取共享设备服务状态。")}
        defer{Darwin.close(fd)}
        var checked=stat()
        guard fstat(fd,&checked)==0,checked.st_dev==meta.st_dev,checked.st_ino==meta.st_ino else{
            throw SetupIssue("共享设备服务状态已变化，请重试。")
        }
        if flock(fd,LOCK_SH|LOCK_NB)==0{
            _=flock(fd,LOCK_UN)
            // A stale unlocked record does not establish ownership. The
            // existing Runtime join/owner protocol handles safe idle recovery.
            return nil
        }
        guard errno==EWOULDBLOCK else{throw SetupIssue("无法核实共享设备服务是否仍在使用。")}
        try transfer?.check()
        transfer?.update("正在核对已使用的共享设备服务",nil)
        let recordFile=folder.appendingPathComponent("shared-v1.json")
        guard safe(recordFile,.typeRegular),let bytes=try? Data(contentsOf:recordFile),bytes.count<1024,
              let record=try? JSONSerialization.jsonObject(with:bytes) as? [String:Any],
              let pid=record["pid"] as? Int,pid>1,pid<=Int(Int32.max),
              record["version"] as? String==selected.version,record["digest"] as? String==selected.digest else{
            throw SetupIssue("其他应用正在使用不同的设备服务。请待其结束连接后重试，现有采集和数据未改变。")
        }
        var path=[CChar](repeating:0,count:4096)
        let n=path.withUnsafeMutableBytes{buffer in proc_pidpath(Int32(pid),buffer.baseAddress,UInt32(buffer.count))}
        guard n>0 else{throw SetupIssue("共享设备服务进程已变化，请重试。")}
        let image=String(cString:path)
        // First recognize the independently pinned offline interpreter.
        let bundled=host.appendingPathComponent("bin/python3.12")
        if image==bundled.path || image==bundled.resolvingSymlinksInPath().path {
            return try verifyHost(host,transfer)
        }
        // Otherwise identify a known PSF interpreter from the existing trusted
        // resolver (not any record-supplied path). A framework may actually
        // execute its verified Resources/Python.app binary.
        if let framework=try MacTrust.locate() {
            let base=framework.deletingLastPathComponent().deletingLastPathComponent()
            let appImage=base.appendingPathComponent("Resources/Python.app/Contents/MacOS/Python")
            let known=[framework.path,framework.resolvingSymlinksInPath().path,
                       appImage.path,appImage.resolvingSymlinksInPath().path]
            if known.contains(image){return framework}
        }
        throw SetupIssue("现有设备服务运行环境无法独立核验，未中断其他应用。请待其自然结束后重试。")
    }

    func availableHost(_ transfer:ComponentTransfer?=nil)throws->URL?{
        if let active=try activeSharedHost(transfer){return active}
        // A failed PSF verification is an error, never an installation trigger.
        if offlineKit==nil,let framework=try MacTrust.locate(){return framework}
        var st=stat()
        if lstat(host.path,&st) != 0 {
            if errno==ENOENT{return nil}
            throw Standalone.invalid
        }
        return try verifyHost(host,transfer)
    }

    private func requireLocalKit(_ transfer:ComponentTransfer)throws->URL {
        guard hasOfflineKit else {throw SetupIssue("随包设备组件缺失，请重新获取完整的 安装器。")}
        return try prepareHost(transfer)
    }
    func prepareHost(_ transfer:ComponentTransfer)throws->URL {
        try transfer.check()
        let support=root.deletingLastPathComponent()
        let home=support.deletingLastPathComponent().deletingLastPathComponent()
        guard root.path==home.appendingPathComponent("Library/Application Support/OmniRuntime").path,
              support.resolvingSymlinksInPath().path==support.path,
              safe(home,.typeDirectory),safe(support,.typeDirectory) else{throw Standalone.invalid}
        if let active=try activeSharedHost(transfer){return active}
        if offlineKit==nil,let framework=try MacTrust.locate(){return framework}
        guard mkdir(root.path,0o700)==0 || errno==EEXIST,safe(root,.typeDirectory) else{throw Standalone.invalid}
        let fd=open(root.path,O_RDONLY|O_DIRECTORY|O_NOFOLLOW|O_CLOEXEC)
        guard fd>=0 else{throw Standalone.invalid}
        defer{Darwin.close(fd)}
        let timeout=ProcessInfo.processInfo.systemUptime+900
        while flock(fd,LOCK_EX|LOCK_NB) != 0 {
            guard errno==EWOULDBLOCK,ProcessInfo.processInfo.systemUptime<timeout else{throw SetupIssue("其他应用正在准备组件，请稍后重试。")}
            try transfer.check()
            transfer.update("正在等待共享组件",nil)
            Thread.sleep(forTimeInterval:0.2)
        }
        defer{_=flock(fd,LOCK_UN)}
        try transfer.check()
        if let existing=try availableHost(transfer){return existing}
        transfer.update("正在准备首次连接所需的运行组件",nil)
        let data:Data
        if let kit=offlineKit{transfer.update("正在读取随包运行环境",nil);data=try resource(kit.appendingPathComponent("cpython.tar.gz"),size:Standalone.size,sha:Standalone.archive)}else{throw Standalone.invalid}
        try transfer.check()
        transfer.update("正在核对运行组件",nil)
        guard data.count==Standalone.size,checksum(data)==Standalone.archive else{throw Standalone.invalid}
        let stage=root.appendingPathComponent(".host-"+UUID().uuidString)
        guard mkdir(stage.path,0o700)==0 else{throw SetupIssue("无法写入组件，请检查可用空间后重试。")}
        defer{try? fm.removeItem(at:stage)}
        let archive=stage.appendingPathComponent("host.tgz")
        try data.write(to:archive,options:.withoutOverwriting)
        guard safe(archive,.typeRegular),checksum(try Data(contentsOf:archive))==Standalone.archive else{throw Standalone.invalid}
        try transfer.check()
        transfer.update("正在展开运行组件",nil)
        // The exact digest above pins an audited archive with only regular files
        // and ten sibling-relative links. Do not inherit a shell, PATH or TAR_OPTIONS.
        let task=Process()
        task.executableURL=URL(fileURLWithPath:"/usr/bin/tar")
        task.arguments=["-xzf",archive.path,"--no-same-owner","--no-same-permissions"]
        task.environment=["PATH":"/usr/bin:/bin","LANG":"C"]
        task.currentDirectoryURL=stage
        task.standardInput=FileHandle.nullDevice
        task.standardError=FileHandle.nullDevice
        try task.run()
        let end=ProcessInfo.processInfo.systemUptime+60
        while task.isRunning{
            if transfer.cancelled || ProcessInfo.processInfo.systemUptime>end{task.terminate();break}
            Thread.sleep(forTimeInterval:0.05)
        }
        task.waitUntilExit()
        try transfer.check()
        guard task.terminationStatus==0 else{throw SetupIssue("无法展开组件，请检查可用空间后重试。")}
        transfer.update("正在检查运行环境",nil)
        let incoming=stage.appendingPathComponent("python")
        _=try verifyHost(incoming,transfer)
        try transfer.check()
        guard renamex_np(incoming.path,host.path,UInt32(RENAME_EXCL))==0 else{throw SetupIssue("无法保存运行组件，未覆盖原件。请重试。")}
        return try verifyHost(host,transfer)
    }
}
enum ReleaseRelay {
    static let digest="567dc0e404777eab301470d97d0f958176cddaa011027d8aa68af1fa94bf4c93"
    static let encoded=""
    static func install(in component:DeviceComponent)throws->URL {
        guard let bytes=try? Data(contentsOf:payloadDirectory.appendingPathComponent("runtime_link.pyc")) else{throw SetupIssue("Wave 尚未绑定设备连接组件。")}
        return try component.storeSDK(bytes,digest:component.selected.digest)
    }
}
extension DeviceComponent {
    // Pin supplied by the signed installation or by the verified bootstrap kit.
    fileprivate func storeSDK(_ data:Data,digest:String)throws->URL{
        let unsafe=SetupIssue("设备连接文件或权限不符，已停止。未覆盖已有文件。")
        guard digest.utf8.count==64,!data.isEmpty,checksum(data)==digest,safe(root,.typeDirectory) else{throw unsafe}
        let clients=root.appendingPathComponent("clients",isDirectory:true)
        let dir=clients.appendingPathComponent(digest,isDirectory:true)
        let link=dir.appendingPathComponent("runtime_link.pyc")
        if mkdir(clients.path,0o700) != 0 && errno != EEXIST {throw unsafe}
        guard safe(clients,.typeDirectory) else{throw unsafe}
        var meta=stat()
        if lstat(dir.path,&meta) != 0 {
            guard errno==ENOENT else{throw unsafe}
            let stage=clients.appendingPathComponent(".incoming-"+UUID().uuidString,isDirectory:true)
            guard mkdir(stage.path,0o700)==0 else{throw unsafe}
            defer{try? fm.removeItem(at:stage)}
            let file=stage.appendingPathComponent("runtime_link.pyc")
            try data.write(to:file,options:.withoutOverwriting)
            guard chmod(file.path,0o600)==0,safe(file,.typeRegular),
                  checksum(try Data(contentsOf:file))==digest else{throw unsafe}
            // Parallel clients race to publish a complete directory, never a partial file.
            if renamex_np(stage.path,dir.path,UInt32(RENAME_EXCL)) != 0 && errno != EEXIST {throw unsafe}
        }
        guard safe(dir,.typeDirectory),safe(link,.typeRegular),
              try fm.contentsOfDirectory(atPath:dir.path)==["runtime_link.pyc"],
              checksum(try Data(contentsOf:link))==digest else{throw unsafe}
        return link
    }
}

import Foundation
import CryptoKit
import Security
import Darwin

/// Installation boundary. Only API requirements cross into application code.
enum RuntimeBinding {
    enum Issue:LocalizedError {
        case invalid
        var errorDescription:String? {"无法验证本机 Runtime 登记或文件。已保留现有安装，请修复组件后重试。"}
    }
    private static let key="MIIBigKCAYEA5gsn9cuz8o8n40THemcQETlpKKykojy0OhC6v+NxvjIQHejNjx8hZ1NKp/WN2MWFq3dQ5GY//SErk7mytSOcSz/7al7Qm+0gPO1sYpAnfADJ+Gs01KZqp/i7i+sWXsbUt52ZxaKIWL+fkkLWTHsTMfSJhDXcrVZOBb/miTFlGVLtLScIA619DlkZZ+WTsEeY77ZnCupqtk/ppwP2bWL2+Cra3c5Z9C4/zUG1ykh/pnsDS+mQAkq6dk2NS9OagHPgr13aH3h/V6ZM85ruPAxps/FACoMjfw1XUxweORly7RID4Dz/UkhmmuXCJl2fQ53l32FFg8t2EPI7uWAJSUhBsAlS6An+8vLiY5Xqqh+finyf9Wa7JaCKNj0mae3DbDYDPQrgO/OA88bd8paTB2n0/5ETs6GNuRxNp84rsUEFMMqxgewf00uS3NVWrbjTtuHCLOmwQOQ9FIOaPwGlT2kShulXpNLngQjpd9HewpadF13frGNIee57KMiTkq0Kbm7/AgMBAAE="
    private static func exists(_ path:URL)throws->Bool {
        var info=stat()
        if lstat(path.path,&info)==0{return true}
        guard errno==ENOENT else{throw Issue.invalid}
        return false
    }
    private static func checked(_ path:URL,_ kind:mode_t)throws {
        var info=stat()
        guard lstat(path.path,&info)==0,info.st_mode & S_IFMT == kind,
              info.st_uid==getuid(),info.st_mode & 0o022 == 0 else{throw Issue.invalid}
    }
    private static func read(_ path:URL,_ limit:Int=8388608)throws->Data{
        try checked(path,S_IFREG)
        let fd=open(path.path,O_RDONLY|O_NOFOLLOW|O_CLOEXEC|O_NONBLOCK)
        guard fd>=0 else{throw Issue.invalid}
        let f=FileHandle(fileDescriptor:fd,closeOnDealloc:true)
        defer{try? f.close()}
        var s=stat()
        guard fstat(fd,&s)==0,s.st_uid==getuid(),s.st_mode & S_IFMT == S_IFREG,s.st_mode & 0o022 == 0,
              s.st_nlink==1,s.st_size>0,s.st_size<=limit,
              let bytes=try f.read(upToCount:limit+1),bytes.count==s.st_size else{throw Issue.invalid}
        return bytes
    }
    static func discover(_ root:URL)throws->[String:Any]? {
        guard try exists(root) else{return nil}
        try checked(root,S_IFDIR)
        let receipt=root.appendingPathComponent("api-1.json"),sig=root.appendingPathComponent("api-1.sig")
        guard try exists(receipt) else{
            if try exists(sig){throw Issue.invalid}
            return nil
        }
        let raw=try read(receipt,4096),signature=try read(sig,384)
        let attrs=[kSecAttrKeyType:kSecAttrKeyTypeRSA,kSecAttrKeyClass:kSecAttrKeyClassPublic] as CFDictionary
        guard let der=Data(base64Encoded:key),let pub=SecKeyCreateWithData(der as CFData,attrs,nil),
              SecKeyVerifySignature(pub,.rsaSignatureMessagePKCS1v15SHA256,raw as CFData,signature as CFData,nil),
              let obj=try JSONSerialization.jsonObject(with:raw) as? [String:Any],obj.count==8,
              obj["schema"] as? String=="omni.runtime.binding/1",obj["api"] as? String=="1.0",
              obj["platform"] as? String=="Mac",obj["abi"] as? String=="312",
              let number=obj["inventory"] as? NSNumber, CFGetTypeID(number) != CFBooleanGetTypeID(),
              let count=Int(number.stringValue),(1...100000).contains(count),
              let version=obj["version"] as? String,version.range(of:#"\A[0-9]{1,8}(?:\.[0-9]{1,8}){3}\z"#,options:.regularExpression) != nil,
              let digest=obj["relay"] as? String,digest.range(of:#"\A[a-f0-9]{64}\z"#,options:.regularExpression) != nil else{throw Issue.invalid}
        let engine=root.appendingPathComponent(version),clients=root.appendingPathComponent("clients"),client=clients.appendingPathComponent(digest)
        for dir in [engine,clients,client]{try checked(dir,S_IFDIR)}
        for (path,field) in [(engine.appendingPathComponent("runtime.json"),"manifest"),(client.appendingPathComponent("runtime_link.pyc"),"relay")] {
            let sum=SHA256.hash(data:try read(path)).map{String(format:"%02x",$0)}.joined()
            guard sum==obj[field] as? String else{throw Issue.invalid}
        }
        return obj
    }
}
