FROM alpine:3.22
RUN apk add --no-cache qemu-system-aarch64
COPY --chown=65534:65534 Image root.cpio /
USER 65534
ENTRYPOINT ["qemu-system-aarch64","-no-user-config","-nodefaults","-machine","virt","-cpu","max","-accel","tcg","-smp","1","-m","1024","-display","none","-monitor","none","-serial","none","-nic","none","-no-reboot","-kernel","/Image","-initrd","/root.cpio","-append","console=hvc0 quiet loglevel=0 panic=-1 rdinit=/init","-device","virtio-serial-pci","-chardev","stdio,id=io,signal=off","-device","virtconsole,chardev=io"]
