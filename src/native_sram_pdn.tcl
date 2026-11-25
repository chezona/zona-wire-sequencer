global VPWR_centers VGND_centers
source $::env(SCRIPTS_DIR)/openroad/common/set_global_connections.tcl
set_global_connections
set_voltage_domain -name CORE -power VPWR -ground VGND
define_pdn_grid -name core_grid -voltage_domain CORE -pins Metal4
add_pdn_stripe -grid core_grid -layer Metal1 -width 0.44 -followpins
add_pdn_connect -grid core_grid -layers {Metal1 Metal4}
set VPWR_centers {29240 96680 164120 231560 299000 366440 429715 482755 535795 588835 641875 677235 737070 788570 850635 903675 956715 1009755 1062795 1108280 1175720 1243160 1310600 1378040 1445480 1512920 1580360 1647800 1715240}
set VGND_centers {34860 102300 169740 237180 304620 372060 438555 491595 544635 597675 650715 716470 783420 841795 894835 947875 1000915 1053955 1113900 1181340 1248780 1316220 1383660 1451100 1518540 1585980 1653420 1718940}
foreach {net ordering} {VPWR POWER VGND GROUND} {
    foreach center [set ${net}_centers] {
        set offset [expr {($center - 2880) / 1000.0}]
        add_pdn_stripe -grid core_grid -layer Metal4 -width 2.10 -pitch 134.88 \
            -offset $offset -starts_with $ordering -nets $net -number_of_straps 1
    }
}
source [file join [file dirname [info script]] native_sram_stitch.tcl]
