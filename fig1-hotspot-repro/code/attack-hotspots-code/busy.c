int main(){volatile unsigned long x=0; for(;;){x++; __asm__ __volatile__("" ::: "memory");} return 0;}
