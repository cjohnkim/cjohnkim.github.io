import AppKit
import Foundation

struct ExportError: LocalizedError {
    let message: String
    init(_ message: String) { self.message = message }
    var errorDescription: String? { message }
}

let fm = FileManager.default
let folderSuffix = "/Library/Group Containers/group.com.apple.VoiceMemos.shared/Recordings"
let home = String(cString: getpwuid(getuid()).pointee.pw_dir)
let library = URL(fileURLWithPath: home + folderSuffix, isDirectory: true)
let bookmarkKey = "recordingsFolder"
let options: URL.BookmarkCreationOptions = [.withSecurityScope, .securityScopeAllowOnlyReadAccess]
let supported = ["m4a", "qta"]

func saveBookmark(_ url: URL) throws {
    let data = try url.bookmarkData(options: options, includingResourceValuesForKeys: nil, relativeTo: nil)
    UserDefaults.standard.set(data, forKey: bookmarkKey)
}

func configure() throws {
    let panel = NSOpenPanel()
    panel.title = "Connect Apple Voice Memos"
    panel.message = "Choose the Voice Memos Recordings folder for read-only access by the five-minute memo job."
    panel.prompt = "Connect Recordings"
    panel.canChooseDirectories = true
    panel.canChooseFiles = false
    panel.canCreateDirectories = false
    panel.directoryURL = library
    guard panel.runModal() == .OK, let folder = panel.url else { exit(2) }
    guard folder.standardizedFileURL.path == library.standardizedFileURL.path else {
        throw ExportError("Choose the Recordings folder at ~" + folderSuffix)
    }
    // Verify that the user's grant actually permits enumeration before saving it.
    _ = try fm.contentsOfDirectory(atPath: folder.path)
    try saveBookmark(folder)
    _ = UserDefaults.standard.synchronize()
}

struct Recording: Encodable {
    let name: String
    let size: Int
    let modified: Double
}

func readLibrary(_ arguments: [String]) throws {
    guard let data = UserDefaults.standard.data(forKey: bookmarkKey) else {
        throw ExportError("Open Memo Exporter.app and choose the Voice Memos Recordings folder once.")
    }
    var stale = false
    let folder = try URL(resolvingBookmarkData: data, options: [.withSecurityScope, .withoutUI],
                         relativeTo: nil, bookmarkDataIsStale: &stale)
    guard folder.startAccessingSecurityScopedResource() else {
        throw ExportError("Folder access expired. Reconnect Recordings in Memo Exporter.app.")
    }
    defer { folder.stopAccessingSecurityScopedResource() }
    if stale { try saveBookmark(folder) }
    switch arguments.first {
    case "list" where arguments.count == 2:
        guard let since = Double(arguments[1]) else { throw ExportError("Expected a cutoff time.") }
        let keys: Set<URLResourceKey> = [.isRegularFileKey, .isSymbolicLinkKey, .fileSizeKey, .contentModificationDateKey]
        let urls = try fm.contentsOfDirectory(at: folder, includingPropertiesForKeys: Array(keys), options: [.skipsHiddenFiles])
        var rows: [Recording] = []
        for url in urls where supported.contains(url.pathExtension.lowercased()) {
            let info = try url.resourceValues(forKeys: keys)
            guard info.isRegularFile == true, info.isSymbolicLink != true,
                  let size = info.fileSize, let modified = info.contentModificationDate?.timeIntervalSince1970,
                  modified >= since, size > 0 else { continue }
            rows.append(Recording(name: url.lastPathComponent, size: size, modified: modified))
        }
        try FileHandle.standardOutput.write(contentsOf: JSONEncoder().encode(rows))
    case "export" where arguments.count == 2:
        let name = arguments[1]
        let url = folder.appendingPathComponent(name)
        guard name == url.lastPathComponent, supported.contains(url.pathExtension.lowercased()),
              url.resolvingSymlinksInPath().deletingLastPathComponent().standardizedFileURL.path ==
              folder.resolvingSymlinksInPath().standardizedFileURL.path else { throw ExportError("Invalid recording name.") }
        let input = try FileHandle(forReadingFrom: url)
        defer { try? input.close() }
        while let chunk = try input.read(upToCount: 1024*1024), !chunk.isEmpty {
            try FileHandle.standardOutput.write(contentsOf: chunk)
        }
    default: throw ExportError("Expected list or export.")
    }
}

final class SetupDelegate: NSObject, NSApplicationDelegate {
    func applicationDidFinishLaunching(_ notification: Notification) {
        DispatchQueue.main.async {
            NSApp.activate(ignoringOtherApps: true)
            do {
                try configure()
            } catch {
                NSAlert(error: error).runModal()
                exit(1)
            }
            NSApp.terminate(nil)
        }
    }
}

let arguments = Array(CommandLine.arguments.dropFirst()).filter { !$0.hasPrefix("-psn_") }
if arguments.isEmpty {
    let app = NSApplication.shared
    let delegate = SetupDelegate()
    app.delegate = delegate
    app.setActivationPolicy(.regular)
    app.run()
} else {
    do {
        try readLibrary(arguments)
    } catch {
        FileHandle.standardError.write(Data((error.localizedDescription + "\n").utf8))
        exit(1)
    }
}
