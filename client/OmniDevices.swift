import Foundation
import CryptoKit
import Darwin
import CoreBluetooth
import class AppKit.NSWorkspace

private final class RadioState: NSObject, CBCentralManagerDelegate {
    private let lock = NSLock()
    private var value: CBManagerState = .unknown
    func centralManagerDidUpdateState(_ central: CBCentralManager) {
        lock.lock()
        value = central.state
        lock.unlock()
    }
    func read() -> CBManagerState {
        lock.lock()
        defer { lock.unlock() }
        return value
    }
}

/// Compile with the verified installation provider (DeviceComponent and RuntimeBinding).
/// Bind one instance to the host's device page. Keep selection empty after every
/// scan, even for one result. Only a separate user action may call connect.
public actor OmniDevices {
    private static let publicKey = "__PUBLIC_KEY__"
    private typealias Object = [String: Any]

    public struct Device: Sendable, Identifiable, Hashable {
        public let id: String
        public let label: String
        public let model: String
        /// The source was already active at scan time. This is not a selection.
        public let connected: Bool
        fileprivate let batch: UUID
    }

    public struct Channel: Sendable {
        public let name: String
        public let quality: String
        public let valid: Bool
        public let site: String?
    }

    public struct Reading: Sendable {
        public let id: String
        public let source: String
        public let connected: Bool
        public let channels: [Channel]
        public let hz: Int
        public let epoch: String
        public let cursor: Int
        public let overall: String
    }

    public struct Failure: LocalizedError, Sendable {
        public let code: String
        public let text: String
        public var errorDescription: String? { text }
        fileprivate init(_ text: String, _ code: String = "COMPONENT_ERROR") {
            self.text = text
            self.code = code
        }
        fileprivate static let invalid = Failure("无法核对 OmniRuntime 响应，请重新搜索。", "INVALID_RESPONSE")
        fileprivate static let busy = Failure("设备正忙，请先停止当前操作。", "DEVICE_BUSY")
        fileprivate static let disconnected = Failure("设备连接已断开，请重新搜索。", "DISCONNECTED")
    }

    // The host owns only its relay, never the shared Runtime process.
    private var relay: Process?
    private var input = Pipe(), output = Pipe()
    private var serial = 0
    private var job = ""
    private var batch: UUID?
    private var choices = Set<Device>()
    private var device = ""
    private var firstSignalDeadline: TimeInterval = 0
    private var received = false

    public init() {}

    deinit { try? input.fileHandleForWriting.close() }

    private func open() throws {
        guard relay == nil else { throw Failure("已有设备连接，请先停止。") }
        let home = FileManager.default.homeDirectoryForCurrentUser
        let base = home.appendingPathComponent("Library/Application Support/OmniRuntime")
        let support = base.deletingLastPathComponent()
        let component = DeviceComponent(root: base,
            legacy: support.appendingPathComponent("WaveTrial19768/OmniRuntime"))
        guard base.resolvingSymlinksInPath().path == base.path,
              let root = try component.existing(), let host = component.engine else {
            throw Failure("本机 Runtime 不完整，蓝牙搜索尚未开始。")
        }
        let digest = component.selected.digest
        let link: URL
        if let record = try RuntimeBinding.discover(base) {
            guard record["relay"] as? String == digest,
                  record["manifest"] as? String == component.selected.manifest else { throw Failure.invalid }
            link = base.appendingPathComponent("clients/"+digest+"/runtime_link.pyc")
        } else {
            // Only an independently verified bootstrap may use the bundled link.
            guard let resources=Bundle.main.resourceURL,
                  digest == CompatibleEngine.published.digest,
                  component.selected.manifest == CompatibleEngine.published.manifest else { throw Failure.invalid }
            link = resources.appendingPathComponent("OmniRuntime-API-1.0/runtime_link.pyc")
            let sig = resources.appendingPathComponent("runtime_link.sig")
            guard [link, sig].allSatisfy({ $0.path == $0.resolvingSymlinksInPath().path }),
                  let raw = Data(base64Encoded: Self.publicKey),
                  let key = try? Curve25519.Signing.PublicKey(rawRepresentation: raw),
                  let code = try? Data(contentsOf: link), let signature = try? Data(contentsOf: sig),
                  key.isValidSignature(signature, for: code) else { throw Failure.invalid }
        }
        guard link.path == link.resolvingSymlinksInPath().path,
              let code = try? Data(contentsOf: link), component.checksum(code) == digest else {
            throw Failure.invalid
        }
        let process = Process()
        process.executableURL = host
        process.currentDirectoryURL = root
        process.arguments = ["-ISB", "-X", "pycache_prefix=/dev/null", link.path, root.path, "device"]
        process.environment = ["HOME": home.path, "PATH": "/usr/bin:/bin"]
        input = Pipe(); output = Pipe()
        process.standardInput = input
        process.standardOutput = output
        process.standardError = FileHandle.nullDevice
        _ = fcntl(input.fileHandleForWriting.fileDescriptor, F_SETNOSIGPIPE, 1)
        try process.run()
        relay = process
        serial = 0
        let info = try call("runtime.negotiate")
        guard info["api_version"] as? String == "1.0",
              info["protocol"] as? String == "omni.device-hub/2",
              info["link_sha256"] as? String == digest,
              info["client_pid"] as? Int32 == process.processIdentifier,
              info["devices"] as? Int == 0 else { throw Failure.invalid }
        let capabilities = try call("runtime.capabilities")
        guard Self.canReadQuality(capabilities) else {
            throw Failure("本机 Runtime 缺少搜索、连接或通道质量接口，请检查组件。")
        }
    }

    static func canReadQuality(_ caps: [String: Any]) -> Bool {
        func boolean(_ name: String, _ expected: Bool) -> Bool {
            guard let value = caps[name] as? NSNumber,
                  CFGetTypeID(value) == CFBooleanGetTypeID() else {return false}
            return value.boolValue == expected
        }
        let need:Set<String> = ["devices.scan.start", "devices.scan.results",
            "devices.scan.cancel", "devices.connect", "devices.status",
            "devices.quality", "devices.release"]
        guard caps["api_version"] as? String == "1.0",
              let methods = caps["methods"] as? [String],
              need.isSubset(of: Set(methods)),
              boolean("raw_eeg",false),boolean("requires_physical_consent",true) else { return false }
        return true
    }

    private func call(_ method: String, _ key: String = "", parameters: Object? = nil) throws -> Object {
        guard relay?.isRunning == true else { throw Failure.disconnected }
        serial += 1
        let params: Object = serial == 1 ? ["versions": ["1.0"]] : (parameters ?? ["key": key])
        let request: Object = ["api": "1.0", "id": serial, "method": method, "params": params]
        let line = try JSONSerialization.data(withJSONObject: request) + Data([10])
        guard line.count <= 2048 else { throw Failure.invalid }
        try input.fileHandleForWriting.write(contentsOf: line)
        let long = ["runtime.negotiate", "devices.scan.start", "devices.connect"].contains(method)
        let deadline = ProcessInfo.processInfo.systemUptime + (long ? 65 : 4)
        let reader = output.fileHandleForReading
        var buf = Data()
        while buf.last != 10 {
            let ms = Int32((deadline - ProcessInfo.processInfo.systemUptime) * 1000)
            var fd = pollfd(fd: reader.fileDescriptor, events: Int16(POLLIN), revents: 0)
            guard ms > 0, poll(&fd, 1, ms) > 0 else { throw Failure("设备服务超时，请重新搜索。", "TIMEOUT") }
            let data = reader.availableData
            guard !data.isEmpty else { throw Failure.disconnected }
            guard data.count <= (method == "channels.next" ? 262144 : 65536) - buf.count else { throw Failure.invalid }
            buf.append(data)
        }
        guard !buf.dropLast().contains(10),
              let packet = try JSONSerialization.jsonObject(with: buf) as? Object,
              packet.count == 3, packet["api"] as? String == "1.0",
              let id = packet["id"] as? NSNumber, CFGetTypeID(id) != CFBooleanGetTypeID(),
              ["i","q","s","l"].contains(String(cString: id.objCType)), id.stringValue == String(serial) else { throw Failure.invalid }
        if let error = packet["error"] as? Object {
            switch error["code"] as? String {
            case "NOT_AUTHORIZED": throw Failure("设备服务拒绝了当前会话，请回到应用前台重新搜索。", "SESSION_REJECTED")
            case "DEVICE_BUSY": throw Failure.busy
            case "DISCONNECTED": throw Failure.disconnected
            default: throw Failure("设备操作失败，请重新搜索。", error["code"] as? String ?? "INVALID_RESPONSE")
            }
        }
        if method == "devices.release", let ok = packet["result"] as? NSNumber,
           CFGetTypeID(ok) == CFBooleanGetTypeID(), ok.boolValue { return [:] }
        guard let result = packet["result"] as? Object else { throw Failure.invalid }
        return result
    }

    static func radioReady(_ permission: CBManagerAuthorization, _ state: CBManagerState) throws -> Bool {
        switch permission {
        case .denied: throw Failure("系统已拒绝此应用使用蓝牙。请在系统设置的隐私与安全性中核对蓝牙许可。", "BLUETOOTH_DENIED")
        case .restricted: throw Failure("系统限制此应用使用蓝牙。", "BLUETOOTH_RESTRICTED")
        case .notDetermined: return false
        case .allowedAlways: break
        @unknown default: throw Failure("无法确认蓝牙许可。", "BLUETOOTH_UNKNOWN")
        }
        switch state {
        case .poweredOn: return true
        case .poweredOff: throw Failure("请打开蓝牙，再重新搜索。", "BLUETOOTH_OFF")
        case .unsupported: throw Failure("当前设备不支持低功耗蓝牙。", "BLUETOOTH_UNSUPPORTED")
        case .unauthorized: throw Failure("蓝牙服务未获许可，请检查应用的蓝牙配置。", "BLUETOOTH_UNAVAILABLE")
        default: return false
        }
    }

    private static func requireForeground() throws {
        guard NSWorkspace.shared.frontmostApplication?.processIdentifier == ProcessInfo.processInfo.processIdentifier else {
            throw Failure("请切回应用窗口，重新点击搜索或连接。", "HOST_NOT_FOREGROUND")
        }
    }

    // Only a deliberate scan action enters here. The host requests OS access.
    // This manager never scans or owns a peripheral. The shared engine does both.
    private func prepareRadio(_ request: UUID) async throws {
        try Self.requireForeground()
        _ = try Self.radioReady(CBManager.authorization, .unknown)
        let monitor = RadioState()
        let manager = CBCentralManager(delegate: monitor, queue: .main,
            options: [CBCentralManagerOptionShowPowerAlertKey: false])
        defer { withExtendedLifetime(manager) {} }
        let deadline = ProcessInfo.processInfo.systemUptime + 60
        while !(try Self.radioReady(CBManager.authorization, monitor.read())) {
            guard ProcessInfo.processInfo.systemUptime < deadline else {
                throw Failure("等待系统蓝牙许可或蓝牙就绪超时，请重新搜索。", "BLUETOOTH_TIMEOUT")
            }
            try await Task.sleep(nanoseconds: 150_000_000)
            guard batch == request else { throw CancellationError() }
        }
        try Self.requireForeground()
    }

    /// Search real devices on a foreground user action. A new search invalidates all old choices.
    public func scan() async throws -> [Device] {
        try Task.checkCancellation()
        guard device.isEmpty, batch == nil || !choices.isEmpty else { throw Failure.busy }
        let request = UUID()
        batch = request
        choices.removeAll()
        do {
            if relay == nil { try open() }
            try Task.checkCancellation()
            try await prepareRadio(request)
            guard batch == request else { throw CancellationError() }
            try Task.checkCancellation()
            var result = try call("devices.scan.start")
            job = result["job"] as? String ?? ""
            let deadline = ProcessInfo.processInfo.systemUptime + 20
            while result["state"] as? String == "scanning" {
                guard !job.isEmpty, ProcessInfo.processInfo.systemUptime < deadline else {
                    throw Failure("搜索超时，请重新搜索。", "TIMEOUT")
                }
                try await Task.sleep(nanoseconds: 400_000_000)
                // The actor can have closed and opened a different job during suspension.
                guard batch == request else { throw CancellationError() }
                try Task.checkCancellation()
                result = try call("devices.scan.results", job)
                guard result["job"] as? String == job else { throw Failure.invalid }
            }
            try Task.checkCancellation()
            switch result["state"] as? String {
            case "permission":
                if job.isEmpty {
                    try Self.requireForeground()
                    throw Failure("设备服务未能核对前台应用，搜索尚未开始。", "HOST_CHECK_FAILED")
                }
                throw Failure("采集服务未能访问蓝牙，请检查采集组件的系统许可。", "SCAN_ACCESS_FAILED")
            case "empty": close(); return []
            case "timeout": throw Failure("搜索超时，请重新搜索。", "TIMEOUT")
            case "busy": throw Failure.busy
            case "cancelled": throw CancellationError()
            case "found": break
            default: throw Failure("搜索中断，请检查蓝牙后重试。", "SCAN_FAILED")
            }
            guard !job.isEmpty, let rows = result["results"] as? [Object] else { throw Failure.invalid }
            var seen = Set<String>()
            let devices = try rows.map { row -> Device in
                guard let key = row["id"] as? String,
                      key.range(of: #"\Able-[0-9a-f]{32}\z"#, options: .regularExpression) != nil,
                      seen.insert(key).inserted,
                      let model = row["model"] as? String, !model.isEmpty,
                      let label = row["label"] as? String, !label.isEmpty else { throw Failure.invalid }
                let active = row["connected"] as? Bool ?? label.hasPrefix("已连接 · ")
                return Device(id: key, label: label, model: model, connected: active, batch: request)
            }
            if devices.isEmpty { close() } else { choices = Set(devices) }
            return devices
        } catch {
            if batch == request { close() }
            throw error
        }
    }

    /// Accept only an explicit choice from the latest successful scan on this instance.
    public func connect(_ choice: Device) throws {
        try Task.checkCancellation()
        guard device.isEmpty else { throw Failure.busy }
        guard batch == choice.batch, choices.contains(choice) else {
            throw Failure("设备选择已失效，请重新搜索并选择。", "INVALID_SELECTION")
        }
        do {
            try Self.requireForeground()
            let state = try call("devices.connect", choice.id)
            job = ""
            batch = nil
            choices.removeAll()
            device = choice.id
            try Task.checkCancellation()
            guard state["device_id"] as? String == device else { throw Failure.invalid }
            firstSignalDeadline = ProcessInfo.processInfo.systemUptime + 12
        } catch {
            close()
            throw error
        }
    }

    /// nil means the first signal is still pending. Clear earlier readings on any error.
    /// Epoch changes start a new stream. The cursor counts samples within an epoch.
    public func quality() throws -> Reading? {
        guard !device.isEmpty else { throw Failure.disconnected }
        do {
            try Task.checkCancellation()
            let state = try call("devices.status")
            guard state["device_id"] as? String == device else { throw Failure.disconnected }
            let quality = try call("devices.quality")
            guard state["connected"] as? Bool == true, quality["connected"] as? Bool == true else {
                if !received && ProcessInfo.processInfo.systemUptime < firstSignalDeadline { return nil }
                throw Failure.disconnected
            }
            guard state["provenance"] as? String == "sdk", quality["provenance"] as? String == "sdk",
                  state["virtual"] as? Bool == false, let rows = quality["channels"] as? [Object],
                  let overall = quality["overall"] as? String,
                  let hz = quality["hz"] as? Int, hz > 0,
                  let cursor = quality["cursor"] as? Int, cursor >= 0,
                  let epoch = quality["epoch"] as? String, !epoch.isEmpty else { throw Failure.invalid }
            let channels = try rows.map { row -> Channel in
                guard let name = row["name"] as? String, let level = row["quality"] as? String,
                      let valid = row["valid"] as? Bool else { throw Failure.invalid }
                return Channel(name: name, quality: level, valid: valid, site: row["site"] as? String)
            }
            received = true
            return Reading(id: device, source: "sdk", connected: true, channels: channels,
                           hz: hz, epoch: epoch, cursor: cursor, overall: overall)
        } catch {
            close()
            throw error
        }
    }

    public struct ChannelWindow: Sendable {
        public let epoch: String
        public let cursor: Int
        public let timestamp: Double
        public let hz: Int
        public let microvolts: [String:[Double]]
    }

    private var lease: (id: String, sites: Set<String>, minHz: Int, windowMs: Int)?
    private var previous: (epoch: String, cursor: Int, hz: Int)?

    /// The host displays these sites before asking the wearer to confirm them.
    public func pendingMapping() throws -> (sites: [String], token: String)? {
        guard !device.isEmpty else { throw Failure.disconnected }
        let state = try call("devices.status")
        guard state["device_id"] as? String == device else { throw Failure.disconnected }
        guard let token = state["mapping_token"] as? String else { return nil }
        guard let sites = state["sites"] as? [String], !sites.isEmpty else { throw Failure.invalid }
        return (sites, token)
    }

    public func confirmMapping(_ token: String, confirmed: Bool) throws {
        guard confirmed, !token.isEmpty else { throw Failure("需要核对实际佩戴点位。", "MAPPING_REQUIRED") }
        try Self.requireForeground()
        try stopChannels()
        _ = try call("devices.confirmMapping", token)
    }

    /// Invoke only after presenting the local scope of this specific validated app.
    public func subscribeChannels(sites: [String], minHz: Int, seconds: Int, consent: Bool, windowMs: Int = 1000) throws {
        try stopChannels()
        guard !device.isEmpty else { throw Failure.disconnected }
        guard consent else { throw Failure("未允许使用通道数据。", "NOT_AUTHORIZED") }
        try Self.requireForeground()
        guard (20...1000).contains(windowMs) else { throw Failure("当前窗口不兼容。", "INCOMPATIBLE") }
        var spec: Object = ["sites":sites,"minHz":minHz,"reference":"device","unit":"uV","quality":"valid"]
        if windowMs != 1000 { spec["window_ms"] = windowMs }
        let reply = try call("channels.subscribe", parameters:["input":spec,"consent":true,"ttl_seconds":seconds])
        guard let id = reply["subscription"] as? String, id.count == 32 else { close(); throw Failure.invalid }
        lease = (id, Set(sites), minHz, windowMs)
    }

    /// This adapter accepts only real SDK windows. Do not forward samples to a web view.
    public func nextChannels() throws -> ChannelWindow? {
        guard let lease else { throw Failure("本次使用已结束。", "REVOKED") }
        do {
            try Task.checkCancellation()
            let frame = try call("channels.next", parameters:["subscription":lease.id])
            guard frame["source"] as? String == "sdk", frame["quality"] as? String == "valid",
                  frame["unit"] as? String == "uV", frame["reference"] as? String == "device",
                  let epoch = frame["epoch"] as? String, !epoch.isEmpty,
                  let cursor = frame["cursor"] as? Int, cursor >= 0,
                  let timestamp = frame["timestamp"] as? Double, timestamp.isFinite,
                  let hz = frame["hz"] as? Int, hz >= lease.minHz, hz <= 1000,
                  hz * lease.windowMs % 1000 == 0,
                  let samples = frame["samples"] as? [String:[Double]], Set(samples.keys) == lease.sites,
                  samples.values.allSatisfy({ $0.count == hz * lease.windowMs / 1000 && $0.allSatisfy(\.isFinite) })
            else { throw Failure.invalid }
            if let old = previous {
                guard old.epoch == epoch, old.hz == hz, old.cursor + hz * lease.windowMs / 1000 == cursor else { throw Failure.disconnected }
            }
            try Task.checkCancellation()
            previous = (epoch,cursor,hz)
            return ChannelWindow(epoch:epoch,cursor:cursor,timestamp:timestamp,hz:hz,microvolts:samples)
        } catch let error as Failure where error.code == "NO_NEW_EVENT" {
            return nil
        } catch {
            try? stopChannels()
            throw error
        }
    }

    public func stopChannels() throws {
        guard let id = lease?.id else { return }
        lease = nil
        previous = nil
        do {
            let reply = try call("channels.revoke", parameters:["subscription":id])
            guard reply["revoked"] as? Bool == true else { throw Failure.invalid }
        } catch {
            close()
            throw error
        }
    }

    /// Cancel discovery or discard its selection. Active acquisition requires close().
    public func cancel() {
        if device.isEmpty { close() }
    }

    /// Release only this host's device reference, cancel any search and close its pipes.
    public func close() {
        lease = nil
        previous = nil
        if !device.isEmpty { _ = try? call("devices.release") }
        if !job.isEmpty { _ = try? call("devices.scan.cancel", job) }
        try? input.fileHandleForWriting.close()
        job = ""
        batch = nil
        choices.removeAll()
        device = ""
        received = false
        firstSignalDeadline = 0
        relay = nil
    }
}
