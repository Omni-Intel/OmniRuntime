import Foundation
enum Build {static let team=""}
@main struct Test {
    static func main()throws{
        let base=URL(fileURLWithPath:CommandLine.arguments[1])
        do {try Trust.verifyFramework(base);print("PASS Python.framework with PSF entrypoint, app and pinned core")} catch {print("REJECT",error); exit(2)}
    }
}
