import Foundation
import Darwin
import CryptoKit
@testable import ApplePieCore

final class Clock: @unchecked Sendable {
    private let lock = NSLock()
    private var value = 0
    func now() -> Duration { lock.withLock { .seconds(value) } }
    func set(_ seconds: Int) { lock.withLock { value = seconds } }
}

struct Client {
    let url: URL
    let session: String
    func send(_ command: String, _ fields: [String: Any] = [:]) throws -> CaptureResponse {
        var data: [String: Any] = ["version": 3, "session": session, "command": command]
        data.merge(fields) { _, new in new }
        return try LocalCaptureClient.sendRaw(JSONSerialization.data(withJSONObject: data)+Data([10]), socketURL: url)
    }
    func checkout() throws -> CaptureResponse {
        let epoch = try send("status").leaseStatus!.checkoutEpoch
        return try send("checkout", ["checkout_epoch":epoch.uuidString,"checkout_id":UUID().uuidString,"thread_id":session,"display_name":session])
    }
}

func check(_ condition: Bool, _ message: String) {
    guard condition else { fatalError(message) }
}

@main struct RecoveryHarness {
    static func main() async throws {
        let dir = URL(fileURLWithPath: "/tmp/ap-recovery-\(UUID().uuidString.prefix(8))")
        defer { try? FileManager.default.removeItem(at: dir) }
        let url = dir.appendingPathComponent("lab.sock")
        let marker = dir.appendingPathComponent("operation-unresolved")
        let time = Clock()
        let first = LocalCaptureSocket(socketURL: url, now: { time.now() }) { _, _ in .failure("unexpected", "no hardware") }
        try first.start()
        await first.leases.checkStartupInterlock()
        await first.leases.authorize()
        let a = Client(url: url, session: "owner"), b = Client(url: url, session: "recovery"), c = Client(url: url, session: "competitor")
        let lease = try a.checkout().leaseToken!.uuidString
        let lock = dir.appendingPathComponent("basys3.lock")
        try FileManager.default.createDirectory(at: lock, withIntermediateDirectories: false)
        try Data("owner record".utf8).write(to: lock.appendingPathComponent("owner.txt"))
        let gate = dir.appendingPathComponent("basys3-controller.lock")
        let fd = open(gate.path,O_CREAT|O_RDWR,0o600)
        check(fd >= 0 && flock(fd, LOCK_EX|LOCK_NB)==0,"fixture fence")
        let op = try a.send("begin_operation",["lease_token":lease,"sequence":1,"budget_seconds":10,"scope":"exact prior scope"]).operationToken!.uuidString
        let record = try JSONSerialization.jsonObject(with: Data(contentsOf:marker)) as! [String:Any]
        check(record["scope"] as? String == "exact prior scope", "scope not durable")
        let evidence = Data("fixture independent evidence".utf8)
        let digest = SHA256.hash(data:evidence).map { String(format:"%02x",$0) }.joined()
        let plan = "operator-evidence:"+digest
        check(try b.send("recovery_request",["plan":plan]).code=="operation_in_progress","premature recovery")
        time.set(11)
        let attempt = try b.send("recovery_request",["plan":plan]).recovery!.attempt!.id
        check(try c.send("recovery_request",["plan":plan]).code=="recovery_busy","competing request")
        do { try await first.leases.approveRecovery(attemptID:attempt,drain:"fixture"); fatalError("live fence admitted") } catch {}
        check(try a.send("finish_operation",["lease_token":lease,"operation_token":op]).ok==false,"late finish bypassed quarantine")
        close(fd)
        try await first.leases.approveRecovery(attemptID:attempt,drain:"fixture controller exited")
        let grant = try b.send("recovery_request",["plan":plan]).recoveryToken!.uuidString
        check(try c.send("recovery_begin",["recovery_token":grant]).code=="stale_recovery","foreign session admitted")
        check(try b.send("begin_operation",["lease_token":grant,"sequence":1,"budget_seconds":1]).code=="stale_lease","recovery became normal lease")
        check(try b.send("recovery_begin",["recovery_token":grant]).ok,"approved recovery refused")
        check(try b.send("recovery_report",["recovery_token":grant,"result":"failed","evidence":"fixture failure"]).ok,"failure report")
        check(FileManager.default.fileExists(atPath:marker.path),"failure cleared marker")
        let next = try b.send("recovery_request",["plan":plan]).recovery!.attempt!.id
        try await first.leases.approveRecovery(attemptID:next,drain:"fixture retry drain")
        let secondGrant = try b.send("recovery_request",["plan":plan]).recoveryToken!.uuidString
        check(secondGrant != grant,"reused grant")
        check(try b.send("recovery_begin",["recovery_token":secondGrant]).ok,"retry denied")
        first.stop()
        let restarted = LocalCaptureSocket(socketURL:url, now: { time.now() }) { _, _ in .failure("unexpected", "no hardware") }
        try restarted.start(); defer { restarted.stop() }
        await restarted.leases.checkStartupInterlock()
        let retained = try b.send("status").leaseStatus!.recovery!
        check(retained.owner?.threadID == "owner" && retained.session == "owner" && retained.budget == 10 && retained.sequence == 1,"original ownership lost")
        check(retained.scope == "exact prior scope" && retained.attempts.count == 2 && retained.attempts[0].result == "failed" && retained.attempts[0].drain != nil && retained.attempts[0].evidence == "fixture failure","attempt history lost")
        check(try b.send("status").leaseStatus!.operationUnresolved,"restart lost quarantine")
        check(try b.send("recovery_report",["recovery_token":secondGrant,"result":"verified","evidence":"stale"]).code=="stale_recovery","restart accepted old token")
        check(try c.checkout().code=="operation_unresolved","restart granted normal checkout")
        let last = try b.send("recovery_request",["plan":plan]).recovery!.attempt!.id
        try await restarted.leases.approveRecovery(attemptID:last,drain:"fixture post-restart drain")
        let fresh = try b.send("recovery_request",["plan":plan]).recoveryToken!.uuidString
        check(try b.send("recovery_begin",["recovery_token":fresh]).ok,"fresh recovery denied")
        let folder=dir.appendingPathComponent("recovery-evidence").appendingPathComponent(last.uuidString.lowercased())
        try FileManager.default.createDirectory(at:folder,withIntermediateDirectories:true,attributes:[.posixPermissions:0o700])
        try evidence.write(to:folder.appendingPathComponent("operator-evidence.txt"))
        try JSONEncoder().encode(["operator-evidence.txt":digest]).write(to:folder.appendingPathComponent("manifest.json"))
        check(try b.send("recovery_report",["recovery_token":fresh,"result":"verified","evidence":folder.path]).ok,"result denied")
        try Data("tampered".utf8).write(to:folder.appendingPathComponent("operator-evidence.txt"))
        do { try await restarted.leases.completeRecovery(attemptID:last,review:"bad evidence"); fatalError("tampered evidence accepted") } catch {}
        try evidence.write(to:folder.appendingPathComponent("operator-evidence.txt"))
        check(FileManager.default.fileExists(atPath:marker.path),"report alone cleared quarantine")
        try await restarted.leases.completeRecovery(attemptID:last,review:"fixture independent verification")
        check(!FileManager.default.fileExists(atPath:marker.path) && !FileManager.default.fileExists(atPath:lock.path),"resolution did not retire interlocks")
        check(try c.checkout().code=="unauthorized","implicit authorization after recovery")
        await restarted.leases.authorize()
        check(try c.checkout().leaseToken != nil,"normal access not restored")
        for (raw, mode) in [(Data("not-json".utf8), 0o600), (Data("{}".utf8), 0o644)] {
            let isolated = dir.appendingPathComponent(UUID().uuidString.prefix(8).description)
            try FileManager.default.createDirectory(at:isolated,withIntermediateDirectories:true)
            let damaged = isolated.appendingPathComponent("operation-unresolved")
            try raw.write(to:damaged)
            try FileManager.default.setAttributes([.posixPermissions: mode],ofItemAtPath:damaged.path)
            let socket = isolated.appendingPathComponent("lab.sock")
            let broker = LocalCaptureSocket(socketURL:socket) { _,_ in .failure("unexpected","no hardware") }
            try broker.start(); defer { broker.stop() }
            await broker.leases.checkStartupInterlock()
            let client = Client(url:socket,session:"damaged-review")
            let inspected = try client.send("status").leaseStatus!.recovery!
            check(inspected.kind == "damaged-record" && inspected.damagedRecord?.originalMode == UInt16(mode),"damaged marker not inspectable")
            check(try Data(contentsOf:damaged) == raw,"inspection mutated original")
            check(try client.send("recovery_request",["plan":"restore:"+String(repeating:"a",count:64)]).code == "recovery_scope_denied","damaged record inferred write authority")
            let request = try client.send("recovery_request",["plan":plan]).recovery!
            let attempt = request.attempt!.id
            let preserved = URL(fileURLWithPath:request.damagedRecord!.preservedPath)
            check(try Data(contentsOf:preserved)==raw,"original bytes not preserved")
            let permissions = try FileManager.default.attributesOfItem(atPath:damaged.path)[.posixPermissions] as! NSNumber
            check(permissions.intValue == 0o600,"replacement not private")
            try await broker.leases.approveRecovery(attemptID:attempt,drain:"synthetic drain")
            let grant = try client.send("recovery_request",["plan":plan]).recoveryToken!.uuidString
            check(try client.send("recovery_begin",["recovery_token":grant]).ok,"damaged recovery begin failed")
            let folder = isolated.appendingPathComponent("recovery-evidence").appendingPathComponent(attempt.uuidString.lowercased())
            try FileManager.default.createDirectory(at:folder,withIntermediateDirectories:true,attributes:[.posixPermissions:0o700])
            try evidence.write(to:folder.appendingPathComponent("operator-evidence.txt"))
            try JSONEncoder().encode(["operator-evidence.txt":digest]).write(to:folder.appendingPathComponent("manifest.json"))
            check(try client.send("recovery_report",["recovery_token":grant,"result":"verified","evidence":folder.path]).ok,"damaged report refused")
            try await broker.leases.completeRecovery(attemptID:attempt,review:"synthetic independent evidence")
            check(try !FileManager.default.fileExists(atPath:damaged.path) && Data(contentsOf:preserved) == raw,"damaged resolution lost original")
        }
        print("Recovery socket harness passed: scope, active exclusion, deadline, controller fence, competing request, stale credentials, failed retry, restart, review, reauthorization")
    }
}
