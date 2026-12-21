import Foundation
import Virtualization
import Darwin

guard VZVirtualMachine.isSupported, CommandLine.arguments.count == 3 else { exit(64) }
let config = VZVirtualMachineConfiguration()
let linux = VZLinuxBootLoader(kernelURL: URL(fileURLWithPath:CommandLine.arguments[1]))
linux.initialRamdiskURL = URL(fileURLWithPath:CommandLine.arguments[2])
linux.commandLine = "console=hvc0 quiet loglevel=0 panic=-1 rdinit=/init"
config.bootLoader = linux
config.cpuCount = 1
config.memorySize = 1024 * 1024 * 1024
config.networkDevices = []
config.storageDevices = []
config.directorySharingDevices = []
config.socketDevices = []
config.entropyDevices = [VZVirtioEntropyDeviceConfiguration()]
let console = VZVirtioConsoleDeviceSerialPortConfiguration()
console.attachment = VZFileHandleSerialPortAttachment(fileHandleForReading:.standardInput,fileHandleForWriting:.standardOutput)
config.serialPorts = [console]
try config.validate()
let machine = VZVirtualMachine(configuration:config)
let parent = getppid()
let timer = DispatchSource.makeTimerSource(queue:.main)
timer.schedule(deadline:.now()+2, repeating:2)
timer.setEventHandler {
    if getppid() != parent || machine.state == .stopped || machine.state == .error {exit(1)}
}
machine.start { result in
    switch result {
    case .success: timer.resume()
    case .failure(let e): FileHandle.standardError.write(Data("\(e)\n".utf8)); exit(1)
    }
}
dispatchMain()
