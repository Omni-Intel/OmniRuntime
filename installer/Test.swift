import Foundation
enum Build {static let team=""}
@main struct Test {
 static func main()throws{
    let old=try Trust.locate(["/usr/bin/python3"])
    precondition(old==nil)
    let absent=try Trust.locate([])
    precondition(absent==nil)
    guard let path=try Trust.locate() else{throw SetupError(Trust.upgrade)}
    print(path.path)
 }
}
