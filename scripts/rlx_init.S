/* Offline MIPS O32 PID 1 marker. No libc, shell, network or device writes
 * other than messages to the console inherited from the kernel. */
.set noreorder
.set mips1
.text
.globl _start
.ent _start
_start:
    addiu $sp, $sp, -32
    li $a0, 1
    la $a1, ready
    li $a2, ready_len
    li $v0, 4004
    syscall

    la $a0, init_path
    la $a1, argv
    la $a2, envp
    li $v0, 4011
    syscall

    /* execve only returns on error. PID 1 must not exit. */
    li $a0, 2
    la $a1, failed
    li $a2, failed_len
    li $v0, 4004
    syscall
wait_forever:
    li $v0, 4029
    syscall
    b wait_forever
    nop
.end _start

.section .rodata
ready: .ascii "TD5130 RAM: PID 1 before BusyBox\n"
.equ ready_len, . - ready
failed: .ascii "TD5130 RAM: execve /sbin/init failed\n"
.equ failed_len, . - failed
init_path: .asciz "/sbin/init"
path: .asciz "PATH=/bin:/sbin"
term: .asciz "TERM=linux"
.balign 4
argv: .word init_path, 0
envp: .word path, term, 0
