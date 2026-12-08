import Foundation
let job = Process()
job.executableURL = Bundle.main.resourceURL!.appendingPathComponent("bootstrap")
do {
    try job.run()
    job.waitUntilExit()
    exit(job.terminationStatus)
} catch {
    FileHandle.standardError.write(Data(error.localizedDescription.utf8))
    exit(1)
}
