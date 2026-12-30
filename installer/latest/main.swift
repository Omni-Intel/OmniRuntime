import Foundation
import Darwin
import MachO
import CryptoKit

let fm=FileManager.default
let stage=URL(fileURLWithPath:ProcessInfo.processInfo.environment["HOME"]!).appendingPathComponent(".Runtime-"+UUID().uuidString)
let payloadDirectory=stage.appendingPathComponent("kit")
func install()throws {
    guard mkdir(stage.path,0o700)==0 else{throw RuntimeBinding.Issue.invalid}
    defer{try? fm.removeItem(at:stage)}
    guard let header=_dyld_get_image_header(0) else{throw RuntimeBinding.Issue.invalid}
    var size:UInt=0
    let ptr=UnsafeRawPointer(header).assumingMemoryBound(to:mach_header_64.self)
    guard let mem=getsectiondata(ptr,"__DATA","__rtkit",&size),size>0,size<268435456 else{throw RuntimeBinding.Issue.invalid}
    let archive=stage.appendingPathComponent("payload.zip")
    try Data(bytes:mem,count:Int(size)).write(to:archive,options:.withoutOverwriting)
    let task=Process()
    task.executableURL=URL(fileURLWithPath:"/usr/bin/ditto")
    task.arguments=["-x","-k",archive.path,payloadDirectory.path]
    try task.run();task.waitUntilExit()
    guard task.terminationStatus==0,let path=ProcessInfo.processInfo.environment["HOME"],path.hasPrefix("/") else{throw RuntimeBinding.Issue.invalid}
    let home=URL(fileURLWithPath:path),support=home.appendingPathComponent("Library/Application Support")
    guard home.resolvingSymlinksInPath().path==home.path else{throw RuntimeBinding.Issue.invalid}
    let root=support.appendingPathComponent("OmniRuntime")
    let c=DeviceComponent(root:root,legacy:support.appendingPathComponent("WaveTrial19768/OmniRuntime"))
    let transfer=ComponentTransfer()
    let host=try c.prepareHost(transfer)
    let fd=open(root.appendingPathComponent(".api-install.lock").path,O_RDWR|O_CREAT|O_NOFOLLOW|O_CLOEXEC|O_NONBLOCK,0o600)
    guard fd>=0 else{throw RuntimeBinding.Issue.invalid}
    defer{Darwin.close(fd)}
    guard flock(fd,LOCK_EX|LOCK_NB)==0 else{throw RuntimeBinding.Issue.invalid}
    let current=try RuntimeBinding.discover(root)
    if let version=current?["version"] as? String{
        c.selected=try CompatibleEngine.installed(root)
        try c.verifyTree(c.dest)
        if version==RuntimePin.version {
            guard c.selected.manifest==RuntimePin.manifest,c.selected.digest==ReleaseRelay.digest else{throw RuntimeBinding.Issue.invalid}
            return
        }
        guard c.selected.parts.lexicographicallyPrecedes(CompatibleEngine.published.parts) else{throw RuntimeBinding.Issue.invalid}
    }
    c.selected = .published
    try c.checkOtherServices(for:c.selected)
    let data=try Data(contentsOf:payloadDirectory.appendingPathComponent(RuntimePin.name))
    try c.provision(data,with:host,transfer:transfer)
    try c.verifyTree(c.dest)
    let service=root.appendingPathComponent("service")
    guard mkdir(service.path,0o700)==0 || errno==EEXIST else{throw RuntimeBinding.Issue.invalid}
    var meta=stat()
    guard lstat(service.path,&meta)==0,meta.st_mode & S_IFMT==S_IFDIR,meta.st_uid==getuid(),meta.st_mode & 0o022==0 else{throw RuntimeBinding.Issue.invalid}
    let join=open(service.appendingPathComponent("join.lock").path,O_RDWR|O_CREAT|O_NOFOLLOW|O_CLOEXEC|O_NONBLOCK,0o600)
    guard join>=0 else{throw RuntimeBinding.Issue.invalid}
    defer{Darwin.close(join)}
    guard flock(join,LOCK_EX|LOCK_NB)==0 else{throw RuntimeBinding.Issue.invalid}
    signal(SIGTERM,SIG_IGN)
    try c.registerBootstrap()
}
do{try install();print("PASS verified Runtime installation")}catch{print("FAIL",error);exit(1)}
