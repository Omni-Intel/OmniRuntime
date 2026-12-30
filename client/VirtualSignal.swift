// OmniRuntime synthetic adapter. Private parent pipes, no UI, sockets, BLE or app code.
// Build with swiftc -O VirtualSignal.swift -o OmniVirtual
import Foundation

private typealias Object = [String:Any]
private let frameBudget = 256 * 1024
private let requestBudget = 64 * 1024
private struct Refusal: Error {
    let code: String
    init(_ code:String = "INVALID_REQUEST"){ self.code=code }
}
private func positive(_ value:Any?) throws -> Int {
    guard let n=value as? NSNumber, ["q","i","s","l"].contains(String(cString:n.objCType)),
          let i=Int(n.stringValue), i>0 else { throw Refusal() }
    return i
}
private func valid(_ name:String)->Bool {
    !name.isEmpty && name.utf8.count<=64 && name.unicodeScalars.allSatisfy {
        $0.isASCII && (CharacterSet.alphanumerics.contains($0) || "._-".unicodeScalars.contains($0))
    }
}
private struct Profile: Decodable {
    let id,label,reference:String
    let hz:Int
    let sites,channels:[String]
    var description:Object {
        ["id":id,"label":label,"reference":reference,"hz":hz,"sites":sites,"channels":channels]
    }
}
private struct Catalog:Decodable {
    let schema:String
    let sources:[Profile]
    static func load() throws -> [Profile] {
        let dir=URL(fileURLWithPath:CommandLine.arguments[0]).resolvingSymlinksInPath().deletingLastPathComponent()
        let asset=(dir.lastPathComponent=="MacOS" ? dir.deletingLastPathComponent().appendingPathComponent("Resources") : dir)
            .appendingPathComponent("virtual-profiles.json")
        guard asset.resolvingSymlinksInPath().path == asset.path else { throw Refusal("INVALID_CATALOG") }
        let raw=try Data(contentsOf:asset)
        guard raw.count<requestBudget else {throw Refusal("INVALID_CATALOG")}
        let doc=try JSONDecoder().decode(Catalog.self,from:raw)
        guard doc.schema=="omni.synthetic-sources/1", !doc.sources.isEmpty,
              Set(doc.sources.map(\.id)).count==doc.sources.count else {throw Refusal("INVALID_CATALOG")}
        for p in doc.sources {
            guard valid(p.id),!p.label.isEmpty,valid(p.reference),p.hz>0,p.hz<=Int.max/1_000_000,
                  !p.channels.isEmpty,p.channels.count==p.sites.count,
                  Set(p.channels).count==p.channels.count,Set(p.sites).count==p.sites.count,
                  p.channels.allSatisfy(valid),p.sites.allSatisfy({valid($0) && $0==$0.uppercased()})
            else {throw Refusal("INVALID_CATALOG")}
        }
        return doc.sources
    }
}

private final class Subscription {
    let profile:Profile, names:[String], order:[Int], app:String, batch:Int
    let token=UUID().uuidString.replacingOccurrences(of:"-",with:"").lowercased()
    let epoch=UUID().uuidString.lowercased()
    let start=ProcessInfo.processInfo.systemUptime
    let ttl:Double
    let seed=Double.random(in:0...100)
    var cursor=0

    init(_ p:Object, _ profiles:[Profile]) throws {
        guard Set(p.keys)==["input","app","consent","device","ttl_seconds"],
              let approved=p["consent"] as? NSNumber,CFGetTypeID(approved)==CFBooleanGetTypeID(),approved.boolValue,
              let digest=p["app"] as? String,digest.utf8.count==64,
              digest.utf8.allSatisfy({(48...57).contains($0)||(97...102).contains($0)})
        else {throw Refusal("NOT_AUTHORIZED")}
        guard let id=p["device"] as? String, let device=profiles.first(where:{$0.id==id})
        else {throw Refusal("SOURCE_REQUIRED")}
        let seconds=try positive(p["ttl_seconds"])
        guard seconds<=900,let spec=p["input"] as? Object,
              Set(spec.keys)==["kind","names","minHz","unit","reference","quality","batchMs"],
              let kind=spec["kind"] as? String,["sites","channels"].contains(kind),
              let requested=spec["names"] as? [String],!requested.isEmpty,
              Set(requested).count==requested.count else {throw Refusal()}
        guard try positive(spec["minHz"])<=device.hz,spec["unit"] as? String=="uV",
              spec["quality"] as? String=="valid",spec["reference"] as? String==device.reference
        else {throw Refusal("INCOMPATIBLE")}
        let axes=kind=="sites" ? device.sites : device.channels
        let index=Dictionary(uniqueKeysWithValues:axes.enumerated().map{($1,$0)})
        order=try requested.map{ guard let i=index[$0] else {throw Refusal("MAPPING_REQUIRED")};return i }
        let ms=try positive(spec["batchMs"])
        // Packet size is a transport budget. Authors accumulate their own arbitrary windows.
        let nameCost=requested.reduce(0){$0+2*$1.utf8.count+12}
        let budget=(frameBudget-2048-nameCost)/requested.count/32
        guard budget>0 else {throw Refusal("RESOURCE_LIMIT")}
        batch=Int(min(Double(budget),max(1,(Double(device.hz)*Double(ms)/1000).rounded(.up))))
        app=digest; ttl=Double(seconds); profile=device; names=requested
    }

    func frame() throws -> Object {
        let elapsed=ProcessInfo.processInfo.systemUptime-start
        guard elapsed>=0,elapsed<ttl else {throw Refusal("EXPIRED")}
        let available=Int(elapsed*Double(profile.hz))
        guard available-cursor>=batch else {throw Refusal("NO_NEW_EVENT")}
        // Never silently stitch across a suspended consumer.
        guard available-cursor-batch<=2*profile.hz else {throw Refusal("STALE")}
        let end=cursor+batch
        let timestamp=Date().timeIntervalSince1970-(elapsed-Double(end)/Double(profile.hz))
        var samples=[String:[Double]]()
        for (i,channel) in order.enumerated() {
            let offset=Double(channel)*0.6+seed
            var values=[Double]()
            values.reserveCapacity(batch)
            for n in cursor..<end {
                let t=Double(n)/Double(profile.hz)
                let slow=sin(1.6*t+offset*0.3)
                let a=(16+12*slow)*sin(2*Double.pi*10*t+offset)
                let b=(13-10*slow)*sin(2*Double.pi*19*t+offset)
                values.append(a+b+Double.random(in:-2...2))
            }
            samples[names[i]]=values
        }
        cursor=end
        return ["source":"virtual","epoch":epoch,"cursor":cursor,"timestamp":timestamp,
                "hz":profile.hz,"unit":"uV","reference":profile.reference,"quality":"valid",
                "names":names,"samples":samples]
    }
}

private final class PipeSession {
    let profiles:[Profile]
    var lease:Subscription?
    init(_ profiles:[Profile]){self.profiles=profiles}
    func execute(_ method:String,_ params:Object)throws -> Any {
        switch method {
        case "signals.list":
            guard params.isEmpty else {throw Refusal()}
            return profiles.map(\.description)
        case "signals.subscribe":
            lease=nil
            let sub=try Subscription(params,profiles)
            lease=sub
            return ["subscription":sub.token,"batchSamples":sub.batch,"hz":sub.profile.hz,"names":sub.names] as Object
        case "signals.next","signals.revoke":
            guard let sub=lease else {throw Refusal("REVOKED")}
            guard Set(params.keys)==["app","subscription"],params["app"] as? String==sub.app,
                  params["subscription"] as? String==sub.token else {throw Refusal("IDENTITY_MISMATCH")}
            if method=="signals.revoke" {lease=nil;return ["revoked":true]}
            return try sub.frame()
        default: throw Refusal("UNSUPPORTED")
        }
    }
    func run() {
        var serial=0
        while let line=readLine() {
            guard line.utf8.count<=requestBudget,let raw=try? JSONSerialization.jsonObject(with:Data(line.utf8)) as? Object,
                  Set(raw.keys)==["id","method","params"],let seq=try? positive(raw["id"]),seq==serial+1,
                  let method=raw["method"] as? String,let params=raw["params"] as? Object else {break}
            serial=seq
            var reply:Object=["id":seq]
            do {reply["result"]=try execute(method,params)}
            catch {
                let code=(error as? Refusal)?.code ?? "INTERNAL"
                if code != "NO_NEW_EVENT" {lease=nil}
                reply["error"]=["code":code]
            }
            guard var bytes=try? JSONSerialization.data(withJSONObject:reply),bytes.count<frameBudget else {break}
            bytes.append(10)
            do { try FileHandle.standardOutput.write(contentsOf:bytes) } catch { break }
        }
        lease=nil
    }
}
do {try PipeSession(Catalog.load()).run()} catch {exit(2)}
