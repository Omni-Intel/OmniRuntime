import Foundation
import CryptoKit

struct SetupError: LocalizedError {
    let message:String
    init(_ message:String){self.message=message}
    var errorDescription:String? { message }
}

enum Trust {
    // System-wide entry points only. Never execute an interpreter from cwd,
    // a project virtualenv or a login shell before validating its identity.
    static let upgrade="当前组件需要 Apple 芯片版 Python 3.12。请升级现有环境后重新检查，或暂时关闭此窗口。不会下载或更改 Python。"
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
    static let fm=FileManager.default
    static func fail(_ message:String) -> SetupError { SetupError(message) }

    static func verifyFile(_ file:URL, _ digest:String, size:Int64?=nil) throws {
        let attrs=try fm.attributesOfItem(atPath:file.path)
        guard !digest.isEmpty,attrs[.type] as? FileAttributeType == .typeRegular,
              size == nil || size == (attrs[.size] as? NSNumber)?.int64Value else {
            throw fail("文件缺失或大小不符。请重新下载完整安装包。")
        }
        let hash=SHA256.hash(data:try Data(contentsOf:file,options:.mappedIfSafe)).map{String(format:"%02x",$0)}.joined()
        guard hash==digest else {throw fail("文件校验失败，已停止。请从官方渠道重新下载。")}
    }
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
        guard !team.isEmpty else {throw fail("此安装助手尚未完成开发者签名和公证，请等待正式版本。")}
        let req="anchor apple generic and certificate leaf[subject.OU] = \"\(team)\" and identifier \"\(id)\" and notarized"
        try check("/usr/bin/codesign", ["--verify","--strict","--all-architectures","-R="+req,file.path],
                  "软件来源、完整性或 Apple 公证未通过验证。请保留系统保护。")
    }
    static func assess(_ file:URL,kind:String,origin:String) throws {
        let message="macOS 未认可此软件的发行者或公证。请停止安装。"
        let report=try check("/usr/sbin/spctl",["--assess","--type",kind,"-vv",file.path],message)
        guard report.contains("source=Notarized Developer ID"),report.contains("origin=Developer ID "+origin) else {throw fail(message)}
    }
    static func verifyApp(_ app:URL) throws {
        #if OFFICE_MANUAL
        guard Bundle.main.bundleIdentifier=="cn.omni.runtime.setup.office.manual" else {
            throw fail("内测助手身份不符，请停止安装。")
        }
        try check("/usr/bin/codesign",["--verify","--strict","--all-architectures","-R=identifier \"cn.omni.runtime.setup.office.manual\"",app.path],
            "内测助手完整性验证失败，请停止安装。")
        #else
        try verifyCode(app,team:Build.team,id:"cn.omni.runtime.setup")
        try assess(app,kind:"execute",origin:"Application:")
        #endif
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
