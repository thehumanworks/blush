// The Mac helper owns only the VM. Keep argv framing, output forwarding
// and the user's exit status in the common host launcher.
import Darwin
import Dispatch
import Foundation
import Virtualization

func fail(_ message: String) -> Never {
    FileHandle.standardError.write(Data("blush-vm: \(message)\n".utf8))
    exit(125)
}

final class Runtime: NSObject, VZVirtualMachineDelegate {
    func guestDidStop(_ virtualMachine: VZVirtualMachine) { exit(0) }
    func virtualMachine(_ vm: VZVirtualMachine, didStopWithError error: Error) {
        fail(error.localizedDescription)
    }
    func virtualMachine(_ vm: VZVirtualMachine, networkDevice: VZNetworkDevice,
                        attachmentWasDisconnectedWithError error: Error) {
        fail(error.localizedDescription)
    }
}

let args = CommandLine.arguments
guard VZVirtualMachine.isSupported else { fail("virtualization is unavailable") }
if args.count == 2 && args[1] == "--probe" {
    print("Virtualization.framework is available.")
    exit(0)
}
guard args.count == 6, let control = Int32(args[2]), let log = Int32(args[3]),
      ["offline", "nat"].contains(args[4]), let parent = Int32(args[5]), parent > 1,
      parent == getppid() else { fail("invalid boot request or missing parent") }

// Match QEMU's exit-with-parent. A quiet guest may never write again
// after a launcher is killed. Check the parent on both sides of arming.
let watch = DispatchSource.makeProcessSource(identifier: parent, eventMask: .exit, queue: .main)
watch.setEventHandler { exit(125) }
watch.activate()
guard getppid() == parent else { exit(125) }

let config = VZVirtualMachineConfiguration()
config.cpuCount = 1
config.memorySize = 512 * 1024 * 1024
let assets = URL(fileURLWithPath: args[1], isDirectory: true)
let loader = VZLinuxBootLoader(kernelURL: assets.appendingPathComponent("Image"))
loader.initialRamdiskURL = assets.appendingPathComponent("initrd")
loader.commandLine = "console=hvc0 panic=1 loglevel=4"
config.bootLoader = loader
config.entropyDevices = [VZVirtioEntropyDeviceConfiguration()]
do {
    let disk = try VZDiskImageStorageDeviceAttachment(
        url: assets.appendingPathComponent("tools.squashfs"), readOnly: true)
    config.storageDevices = [VZVirtioBlockDeviceConfiguration(attachment: disk)]
} catch { fail(error.localizedDescription) }
let share = VZVirtioFileSystemDeviceConfiguration(tag: "project")
share.share = VZSingleDirectoryShare(directory: VZSharedDirectory(url: URL(fileURLWithPath: "."), readOnly: false))
config.directorySharingDevices = [share]
if args[4] == "nat" {
    let device = VZVirtioNetworkDeviceConfiguration()
    device.attachment = VZNATNetworkDeviceAttachment()
    config.networkDevices = [device]
}

let ports = VZVirtioConsoleDeviceConfiguration()
let boot = VZVirtioConsolePortConfiguration()
boot.isConsole = true
boot.attachment = VZFileHandleSerialPortAttachment(
    fileHandleForReading: nil, fileHandleForWriting: FileHandle(fileDescriptor: log))
ports.ports[0] = boot
let channel = VZVirtioConsolePortConfiguration()
channel.name = "blush"
let wire = FileHandle(fileDescriptor: control)
channel.attachment = VZFileHandleSerialPortAttachment(fileHandleForReading: wire, fileHandleForWriting: wire)
ports.ports[1] = channel
config.consoleDevices = [ports]
do { try config.validate() } catch { fail(error.localizedDescription) }

let runtime = Runtime()
let vm = VZVirtualMachine(configuration: config)
vm.delegate = runtime
vm.start { result in
    if case .failure(let error) = result { fail(error.localizedDescription) }
}
dispatchMain()
