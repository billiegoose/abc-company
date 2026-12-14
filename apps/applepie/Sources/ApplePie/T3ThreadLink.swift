import Foundation

enum T3ThreadLink {
    static let localEnvironmentID: String? = {
        let home = ProcessInfo.processInfo.environment["T3CODE_HOME"]
            .map { URL(fileURLWithPath: $0, isDirectory: true) }
            ?? FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".t3")
        let path = home.appendingPathComponent("userdata/environment-id")
        return (try? String(contentsOf: path, encoding: .utf8))?
            .trimmingCharacters(in: .whitespacesAndNewlines)
    }()

    static func destination(for threadID: String, environmentID: String? = localEnvironmentID) -> URL? {
        let segmentCharacters = CharacterSet(charactersIn: "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_")
        func encode(_ value: String) -> String? {
            guard let first = value.utf8.first, first != 46,
                  value.utf8.allSatisfy({ segmentCharacters.contains(UnicodeScalar($0)) || $0 == 46 || $0 == 58 || $0 == 37 }) else {
                return nil
            }
            return value.addingPercentEncoding(withAllowedCharacters: segmentCharacters)
        }
        guard let environmentID, let environment = encode(environmentID), let thread = encode(threadID) else {
            return nil
        }
        // Use the app's registered desktop route, with an encoded path segment for each ID.
        return URL(string: "t3code://threads/\(environment)/\(thread)")
    }
}
