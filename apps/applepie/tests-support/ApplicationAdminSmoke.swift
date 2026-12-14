import Darwin
import Foundation
import ApplePieCore

// Test-only executable: always receives explicit disposable namespace paths.
@main struct ApplicationAdminSmoke {
    static func main() async {
        let args = CommandLine.arguments
        guard args.count >= 4 else { exit(2) }
        let broker = HeadlessBrokerClient(directory: URL(fileURLWithPath: args[1]))
        let store = ApplicationCredentialStore(supportDirectory: URL(fileURLWithPath: args[2]))
        do {
            switch args[3] {
            case "list":
                for app in try await broker.applications(in: store) {
                    print("\(app.name):\(app.revoked ? "revoked" : "registered"):\(app.credential)")
                }
            case "register", "revoke":
                guard args.count == 5 else { exit(2) }
                try await broker.administerApplication(args[4], register: args[3] == "register", in: store)
                print("OK")
            default: exit(2)
            }
        } catch {
            print(error.localizedDescription)
            exit(1)
        }
    }
}
