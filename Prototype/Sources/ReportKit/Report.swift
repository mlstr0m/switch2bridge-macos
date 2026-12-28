public struct Report {
    public let buttons: [String]
    public let axes: [Double]

    public init?(body: [UInt8]) {
        guard body.count >= 11 else { return nil }
        let labels = [
            ["B","A","Y","X","R","ZR","+","RS"],
            ["DDOWN","DRIGHT","DLEFT","DUP","L","ZL","-","LS"],
            ["HOME","CAPT","GR","GL","C"]
        ]
        var down: [String] = []
        for (index, row) in labels.enumerated() {
            for (bit, label) in row.enumerated() where body[2 + index] & (1 << bit) != 0 {
                down.append(label)
            }
        }
        buttons = down
        func pair(_ i: Int) -> [Int] {
            let packed = Int(body[i + 1])
            return [Int(body[i]) | ((packed & 15) << 8),
                    (packed >> 4) | (Int(body[i + 2]) << 4)]
        }
        axes = (pair(5) + pair(8)).map { Double($0 - 2048) / 2048 }
    }
}
