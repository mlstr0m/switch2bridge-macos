import XCTest
import ReportKit

final class Parity: XCTestCase {
    struct Fixture: Decodable {
        let body: [UInt8]
        let buttons: [String]
        let axes: [Double]?
    }

    func testPythonFixtures() throws {
        let url = try XCTUnwrap(Bundle.module.url(forResource: "reports", withExtension: "json"))
        let fixtures = try JSONDecoder().decode([Fixture].self, from: Data(contentsOf: url))
        XCTAssertEqual(fixtures.count, 40)
        for item in fixtures {
            let report = Report(body: item.body)
            XCTAssertEqual(report?.buttons ?? [], item.buttons, String(describing: item.body))
            XCTAssertEqual(report?.axes, item.axes, String(describing: item.body))
        }
    }
}
